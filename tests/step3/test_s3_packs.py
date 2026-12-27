"""STEP 3 음원 팩: 설치·제거·이동·검사·복구·내려받기. 팩과 서버는 시험이 만든 것이다(실제 음원 팩이 아니다)."""
from __future__ import annotations

import http.server
import json
import os
import shutil
import ssl
import subprocess
import sys
import threading
import zipfile
from pathlib import Path

import pytest

from sonaria.core.errors import SonariaError
from sonaria.core.tasks import CancelToken, TaskCancelled
from sonaria.library import packs as packs_mod
from sonaria.library.download import check_url, download
from sonaria.library.index import LibraryIndex
from sonaria.library.packs import MANIFEST, PackStore, build_pack, check_path
from sonaria.library.scan import scan_file
from tests.step2.s2util import ROOT, synth_instruments

from .test_s3_library import _sfz, _wait

pytestmark = pytest.mark.usefixtures("qapp")
META = {"id": "test-pack", "name": "시험 팩", "license": "CC0-1.0", "source_url": "https://example.org/pack", "redistribution": "allowed"}


def _pack(tmp: Path, version="1.0", name=None, extra: dict | None = None, **meta) -> Path:
    src = tmp / f"src-{version}"
    if not src.exists():
        _sfz(src / "악기 하나", "첼로 시험.sfz")
        shutil.copy(synth_instruments()["sf2"], src / "음색.sf2")
        for k, v in (extra or {}).items():
            (src / k).write_bytes(v)
    out = tmp / (name or f"팩 {version}.zip")
    build_pack(src, out, version=version, **{**META, **meta})
    return out


def _store(tmp: Path) -> PackStore:
    return PackStore(LibraryIndex(tmp / "lib" / "index.sqlite"), tmp / "설치 폴더")


def _tree(p: Path) -> list[str]:
    return sorted(x.relative_to(p).as_posix() for x in p.rglob("*")) if p.exists() else []


def _code(fn) -> str:
    with pytest.raises(SonariaError) as e:
        fn()
    assert "{" not in e.value.message and e.value.message != e.value.code      # 문구가 있다
    return e.value.code


def _rezip(src: Path, dst: Path, edit) -> Path:
    """edit(이름, 내용, ZipInfo) -> (이름, 내용) 또는 None(뺀다)."""
    with zipfile.ZipFile(src) as a, zipfile.ZipFile(dst, "w") as b:
        for i in a.infolist():
            r = edit(i.filename, a.read(i), i)
            if r is not None:
                z = zipfile.ZipInfo(r[0])
                z.filename = r[0]                    # Windows의 ZipInfo는 역슬래시를 바꾼다. 원래 이름을 그대로 넣는다
                z.external_attr = i.external_attr
                b.writestr(z, r[1])
    return dst


# ---------------------------------------------------------------- 이름
@pytest.mark.parametrize("bad", [
    "../x.wav", "a/../../x.wav", "/etc/x", "C:/x.wav", "c:x.wav", "..\\x.wav", "a\\b.wav", "\\\\server\\x", "a//b", "./a", "a/", "", "a/.",
    "con", "CON.wav", "a/nul.txt", "Com1.sfz", "lpt¹.wav", "aux .wav", "a./b.wav", "a /b.wav", " a.wav", "x.wav.", "x.wav ", "a\0b", "a\nb",
    "a?.wav", "a*.wav", "a|b", "a<b", 'a"b', "x:stream", "가" * 161, "\ud800.wav"])
def test_bad_paths(bad):
    assert _code(lambda: check_path(bad)) == "library.pack.error.path"


def test_good_paths():
    for p in ("a.wav", "한글 폴더/첼로 #1 (f).wav", "console/con1.wav", "a.b/c..d.wav", ".hidden/x", "가" * 160):
        check_path(p)


# ---------------------------------------------------------------- 설치
def test_install_makes_playable_patches(tmp_path, native):
    import numpy as np

    st, z = _store(tmp_path), _pack(tmp_path)
    seen = []
    key, new = st.install(z, progress=seen.append)
    assert (key, new) == ("test-pack@1.0", True) and seen[-1] == 1.0 and seen == sorted(seen)
    assert st.install(z) == (key, False)
    final = st.root / "test-pack" / "1.0"
    assert _tree(st.root)[:2] == ["test-pack", "test-pack/1.0"] and not [p for p in st.root.iterdir() if p.name.startswith(".")]
    rows = st.index.search(state="ready")
    assert rows and all(r["pack_id"] == key and r["license"] == "CC0-1.0" and r["redistribution"] == "allowed" and Path(r["path"]).is_relative_to(final) for r in rows)
    assert {r["engine"] for r in rows} == {"sfizz", "fluidsynth"} and st.verify(key) == []
    r = next(r for r in rows if r["engine"] == "sfizz")
    e = native.Engine(48000.0, 4096, 960)
    t = e.add_track("t", "sfizz", r["path"], 0, 0, 16, True, "standard")
    e.set_events([(0, t, "on", 0, 60, 100)])
    x = e.render_from(0, 12000, 256)
    assert e.shutdown() and np.abs(x).max() > 1e-3


def test_damaged_packs_leave_nothing(tmp_path):
    st, z = _store(tmp_path), _pack(tmp_path)
    data = z.read_bytes()
    link = 0o120777 << 16
    text = json.loads(zipfile.ZipFile(z).read(MANIFEST))
    wav = next(f["path"] for f in text["files"] if f["path"].endswith("hard.wav"))

    def mf(change):
        def edit(n, b, i):
            if n != MANIFEST:
                return n, b
            d = json.loads(b)
            change(d)
            return n, json.dumps(d).encode()
        return edit

    def put(name, content=b"x", attr=0):
        def make(dst):
            shutil.copy(z, dst)
            with zipfile.ZipFile(dst, "a") as a:
                i = zipfile.ZipInfo("t")
                i.filename, i.external_attr = name, attr
                a.writestr(i, content)
        return make

    def sfz_ref(line):
        """SFZ 하나를 바꾸고 크기와 해시도 맞춘다. 내용이 나쁜 팩을 흉내 낸다."""
        import hashlib

        body = line.encode()

        def edit(n, b, i):
            if n.endswith(".sfz"):
                return n, body
            if n == MANIFEST:
                d = json.loads(b)
                for f in d["files"]:
                    if f["path"].endswith(".sfz"):
                        f.update(size=len(body), sha256=hashlib.sha256(body).hexdigest())
                return n, json.dumps(d).encode()
            return n, b
        return edit

    P = "library.pack.error."
    cases = {
        "잘림": (lambda d: d.write_bytes(data[: len(data) // 2]), P + "damaged"),
        "zip 아님": (lambda d: d.write_bytes(b"hello"), P + "damaged"),
        "내용 바뀜": (lambda n, b, i: (n, b"\0" * len(b)) if n == wav else (n, b), P + "hash"),
        "짧은 파일": (lambda n, b, i: (n, b[:-1]) if n == wav else (n, b), P + "hash"),
        "크기 넘침": (lambda n, b, i: (n, b + b"\0" * 5_000_000) if n == wav else (n, b), P + "hash"),
        "파일 빠짐": (lambda n, b, i: None if n == wav else (n, b), P + "listing"),
        "목록에 없음": (put("덤.txt"), P + "listing"),
        "정보 없음": (lambda n, b, i: None if n == MANIFEST else (n, b), P + "manifest"),
        "탈출 zip": (put("../탈출.txt"), P + "path"),
        "역슬래시": (put("..\\탈출.txt"), P + "path"),
        "드라이브": (put("C:/탈출.txt"), P + "path"),
        "링크": (put("링크", b"/etc/passwd", link), P + "entry"),
        "이름 겹침": (put("PACK.JSON"), P + "listing"),
        "탈출 목록": (mf(lambda d: d["files"].append({"path": "../x", "size": 1, "sha256": "0" * 64})), P + "path"),
        "대소문자": (mf(lambda d: d["files"].append({**d["files"][0], "path": d["files"][0]["path"].upper()})), P + "same_name"),
        "분해형 한글": (mf(lambda d: d["files"].append({**d["files"][0], "path": __import__("unicodedata").normalize("NFD", d["files"][0]["path"])})), P + "same_name"),
        "폴더와 파일": (mf(lambda d: d["files"].append({**d["files"][0], "path": "악기 하나"})), P + "same_name"),
        "ID 탈출": (mf(lambda d: d.update(id="../../x")), P + "manifest"),
        "버전 탈출": (mf(lambda d: d.update(version="1/..")), P + "manifest"),
        "버전 끝점": (mf(lambda d: d.update(version="1.")), P + "manifest"),
        "새 형식": (mf(lambda d: d.update(schema_version=2)), P + "manifest"),
        "없는 악기": (mf(lambda d: d["instruments"].append({"path": "없음.sfz"})), P + "manifest"),
        "샘플 탈출": (sfz_ref("<region> sample=../../../../../etc/hosts"), "library.error.outside"),
        "포함 탈출": (sfz_ref('#include "../../../x.sfz"'), "library.error.outside"),
        "샘플 없음": (sfz_ref("<region> sample=none.wav"), P + "missing_sample"),
        "빈 SFZ": (sfz_ref("<group> key=60"), "library.error.sfz_no_regions"),
    }
    got = {}
    for name, (how, _want) in cases.items():
        bad = tmp_path / "bad.zip"
        if how.__code__.co_argcount == 3:
            _rezip(z, bad, how)
        else:
            how(bad)
        got[name] = _code(lambda: st.install(bad))
        assert _tree(st.root) == [] and st.packs() == [] and st.index.search() == [], name
    assert got == {k: v[1] for k, v in cases.items()}
    assert not list(tmp_path.rglob("탈출.txt"))


def test_cancel_and_index_failure_leave_nothing(tmp_path, monkeypatch):
    st, z = _store(tmp_path), _pack(tmp_path)
    tok = CancelToken()
    seen = []

    def prog(v):
        seen.append(v)
        if len(seen) == 2:
            tok.cancel()
    with pytest.raises(TaskCancelled):
        st.install(z, tok, prog)
    assert len(seen) == 2 and _tree(st.root) == [] and st.index.search() == []
    real = st.index.register

    def boom(p, *a, **k):
        if Path(p).suffix == ".sf2":
            raise OSError("디스크 오류")
        return real(p, *a, **k)
    monkeypatch.setattr(st.index, "register", boom)
    with pytest.raises(OSError):
        st.install(z)
    assert _tree(st.root) == [] and st.index.search() == [] and st.packs() == []
    monkeypatch.undo()
    monkeypatch.setattr(packs_mod.shutil, "disk_usage", lambda p: type("D", (), {"free": 10})())
    assert _code(lambda: st.install(z)) == "library.pack.error.space" and _tree(st.root) == []


def test_versions_side_by_side_and_remove(tmp_path):
    st = _store(tmp_path)
    a, _ = st.install(_pack(tmp_path))
    b, _ = st.install(_pack(tmp_path, "2.0", extra={"새 파일.txt": b"2"}))
    changed = _pack(tmp_path, "1.0", name="다른 1.0.zip", license="MIT")
    assert _code(lambda: st.install(changed)) == "library.pack.error.same_version"
    n = len(st.index.search(state="ready"))
    st.remove(a)                                                   # 같은 음원을 가진 2.0으로 이어진다
    rows = st.index.search(state="ready")
    assert len(rows) == n and {r["pack_id"] for r in rows} == {b} and _tree(st.root)[0:2] == ["test-pack", "test-pack/2.0"]
    folder = Path(st.get(b)["path"])
    (folder / "내 메모.txt").write_text("지우지 말 것", encoding="utf-8")
    (folder / "Thumbs.db").write_bytes(b"")
    before = _tree(st.root)
    assert _code(lambda: st.remove(b)) == "library.pack.error.extra" and _tree(st.root) == before
    (folder / "내 메모.txt").rename(tmp_path / "내 메모.txt")
    st.remove(b)
    assert _tree(st.root) == [] and st.packs() == [] and st.index.search() == []
    assert _code(lambda: st.remove(b)) == "library.pack.error.unknown"


def test_verify_reports_changed_files(tmp_path):
    st = _store(tmp_path)
    key, _ = st.install(_pack(tmp_path))
    folder = Path(st.get(key)["path"])
    wav = next(folder.rglob("hard.wav"))
    data = bytearray(wav.read_bytes())
    data[-1] ^= 1
    wav.write_bytes(data)
    (folder / "음색.sf2").unlink()
    assert sorted(Path(p).name for p in st.verify(key)) == ["hard.wav", "음색.sf2"]


@pytest.mark.parametrize("other_disk", [False, True])
def test_move(tmp_path, monkeypatch, other_disk):
    st = _store(tmp_path)
    key, _ = st.install(_pack(tmp_path))
    ids = [r["id"] for r in st.index.search()]
    new = tmp_path / "새 자리"
    if other_disk:
        monkeypatch.setattr(PackStore, "_rename", staticmethod(lambda a, b: False))
        tok = CancelToken()
        with pytest.raises(TaskCancelled):
            st.move(key, new, tok, lambda v: tok.cancel())
        assert _tree(new) == [] and st.verify(key) == [] and st.get(key)["op"] == ""
    dst = st.move(key, new)
    assert dst == (new / "test-pack" / "1.0").resolve() and _tree(st.root) == [] and st.verify(key) == []
    rows = st.index.search(state="ready")
    assert [r["id"] for r in rows] == ids and all(Path(r["path"]).is_relative_to(dst) for r in rows) and st.get(key)["op"] == ""
    (st.root / "test-pack" / "1.0").mkdir(parents=True)
    assert _code(lambda: st.move(key, st.root)) == "library.pack.error.exists" and st.verify(key) == []


# ---------------------------------------------------------------- 중간에 꺼짐
_CHILD = """
import os, sys
from pathlib import Path
from sonaria.library import packs
from sonaria.library.index import LibraryIndex
tmp, what, arg = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
st = packs.PackStore(LibraryIndex(tmp / "lib" / "index.sqlite"), tmp / "설치 폴더")
die = lambda *a, **k: os._exit(9)
if what == "install_extract":
    st.install(Path(arg), progress=lambda v: v > 0.5 and die())
elif what == "install_index":
    st._register = die; st.install(Path(arg))
elif what == "move_index":
    st._commit_move = die; st.move(arg, tmp / "새 자리")
elif what == "copy_index":
    packs.PackStore._rename = staticmethod(lambda a, b: False)
    st._commit_move = die; st.move(arg, tmp / "새 자리")
elif what == "copy_clean":
    packs.PackStore._rename = staticmethod(lambda a, b: False)
    st._clean = die; st.move(arg, tmp / "새 자리")
elif what == "remove_index":
    packs._drop = die; st.remove(arg)
os._exit(0)
"""


@pytest.mark.parametrize("what", ["install_extract", "install_index", "move_index", "copy_index", "copy_clean", "remove_index"])
def test_killed_midway_recovers(tmp_path, what):
    z, st = _pack(tmp_path), _store(tmp_path)
    key = "test-pack@1.0"
    if not what.startswith("install"):
        st.install(z)
    p = subprocess.run([sys.executable, "-c", _CHILD, str(tmp_path), what, str(z) if what.startswith("install") else key],
                       cwd=ROOT, env={**os.environ, "PYTHONUTF8": "1"}, capture_output=True, text=True, encoding="utf-8")
    assert p.returncode == 9, p.stderr
    st = _store(tmp_path)
    r = st.recover()
    assert not r["failed"]
    left = [x for d in (st.root, tmp_path / "새 자리") if d.exists() for x in d.iterdir() if x.name.startswith(".")]
    assert left == []
    if what in ("install_extract", "remove_index"):
        assert st.packs() == [] and st.index.search() == [] and not list(st.root.rglob("*.sfz"))
    else:
        moved = what in ("move_index", "copy_clean")
        root = tmp_path / "새 자리" if moved else st.root
        assert Path(st.get(key)["path"]) == (root / "test-pack" / "1.0").resolve() and st.get(key)["op"] == ""
        assert st.verify(key) == [] and st.index.search(state="problem") == [] and st.index.search()
        assert len(list(tmp_path.glob("설치 폴더/*/*/pack.json")) + list(tmp_path.glob("새 자리/*/*/pack.json"))) == 1   # 사본이 남지 않는다
    assert st.recover() == {"cleaned": 0, "finished": [], "adopted": [], "failed": []}


def test_lost_index_and_old_index(tmp_path):
    st = _store(tmp_path)
    st.install(_pack(tmp_path))
    st.index.db.unlink()
    again = _store(tmp_path)
    assert again.recover()["adopted"] == ["test-pack@1.0"] and again.index.search(state="ready")
    # 앞 판(스키마 1)의 색인은 내용을 지킨 채 올라간다
    import sqlite3
    from contextlib import closing

    from sonaria.library.index import _DDL

    db = tmp_path / "old.sqlite"
    with closing(sqlite3.connect(db)) as c:
        c.executescript(_DDL + "PRAGMA user_version=1;")
        c.execute("INSERT INTO files VALUES('f','/x/a.sfz',1,0,'0','',0,'[]','[]','','','','unknown',0)")
        c.execute("INSERT INTO patches VALUES('f:0:0','f','a','sfizz',0,0,'{}','p','not_done')")
        c.commit()
    r = LibraryIndex(db).search()
    assert len(r) == 1 and r[0]["profile_id"] == "p" and r[0]["pack_id"] == "" and r[0]["target"] == ""


def test_scan_without_limit_still_allows_parent_folder(tmp_path):
    _sfz(tmp_path / "a")
    p = tmp_path / "b" / "x.sfz"
    p.parent.mkdir()
    p.write_text("<region> sample=../a/샘플 폴더/a b.wav", encoding="utf-8")
    assert scan_file(p).missing_samples == ()                       # 사용자가 등록하는 파일은 전처럼 바깥을 가리켜도 된다


# ---------------------------------------------------------------- 내려받기(시험용 로컬 HTTPS 서버)
class _Server:
    def __init__(self, tmp: Path, data: bytes):
        openssl = shutil.which("openssl")
        if openssl is None:
            pytest.skip("openssl 명령이 없어 시험용 인증서를 만들 수 없음")
        cert, key = tmp / "cert.pem", tmp / "key.pem"
        conf = tmp / "o.cnf"
        conf.write_text("[req]\ndistinguished_name=d\nx509_extensions=e\nprompt=no\n[d]\nCN=127.0.0.1\n[e]\nsubjectAltName=IP:127.0.0.1\nbasicConstraints=critical,CA:TRUE\n")
        subprocess.run([openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-config", str(conf), "-keyout", str(key), "-out", str(cert)],
                       check=True, capture_output=True)
        self.data, self.etag, self.cut, self.ranges, self.log = data, '"v1"', 0, True, []
        srv = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def do_GET(self):
                srv.log.append((self.path, self.headers.get("Range"), dict(self.headers)))
                if self.path == "/plain":
                    self.send_response(302); self.send_header("Location", "http://127.0.0.1:1/x"); self.send_header("Content-Length", "0"); self.end_headers(); return
                if self.path == "/moved":
                    self.send_response(302); self.send_header("Location", "/pack.zip"); self.send_header("Content-Length", "0"); self.end_headers(); return
                if self.path != "/pack.zip":
                    self.send_error(404); return
                start, rng = 0, self.headers.get("Range")
                if rng and srv.ranges and self.headers.get("If-Range") == srv.etag:
                    start = int(rng[6:-1])
                    if start >= len(srv.data):
                        self.send_response(416); self.send_header("Content-Length", "0"); self.end_headers(); return
                    self.send_response(206); self.send_header("Content-Range", f"bytes {start}-{len(srv.data) - 1}/{len(srv.data)}")
                else:
                    self.send_response(200)
                self.send_header("ETag", srv.etag)
                self.send_header("Content-Length", str(len(srv.data) - start)); self.end_headers()
                body = srv.data[start:]
                if srv.cut:
                    body, srv.cut = body[: srv.cut], 0
                    self.close_connection = True
                try:
                    for i in range(0, len(body), 65536):
                        self.wfile.write(body[i:i + 65536])
                except OSError:
                    pass
        self.http = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.http.daemon_threads = True
        c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        c.load_cert_chain(cert, key)
        self.http.socket = c.wrap_socket(self.http.socket, server_side=True)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.base = f"https://127.0.0.1:{self.http.server_address[1]}"
        self.ctx = ssl.create_default_context(cafile=str(cert))


@pytest.fixture()
def server(tmp_path, monkeypatch):
    for k in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    d = tmp_path / "server"
    d.mkdir()
    s = _Server(d, os.urandom(3_000_000))
    yield s
    s.http.shutdown()
    s.http.server_close()


def _sha(b: bytes) -> str:
    import hashlib
    return hashlib.sha256(b).hexdigest()


def test_download_resume_and_checks(tmp_path, server):
    url, sha, d = server.base + "/pack.zip", _sha(server.data), tmp_path / "받은 파일"
    get = lambda u=url, h=sha, **k: download(u, h, d, context=server.ctx, timeout=10, **k)  # noqa: E731
    server.cut = 1_000_000
    assert _code(get) == "library.download.error.interrupted"
    part = d / f"{sha}.part"
    have = part.stat().st_size
    assert 0 < have <= 1_000_000
    tok = CancelToken()
    with pytest.raises(TaskCancelled):
        get(token=tok, progress=lambda v: v > 0.6 and tok.cancel())
    assert server.log[-1][1] == f"bytes={have}-" and part.stat().st_size > have
    have = part.stat().st_size
    out = get()
    assert out.read_bytes() == server.data and server.log[-1][1] == f"bytes={have}-" and os.listdir(d) == [out.name]
    n = len(server.log)
    assert get() == out and len(server.log) == n                    # 이미 받았으면 다시 받지 않는다
    out.unlink()
    # 서버의 파일이 바뀌면 조각을 버리고 처음부터
    server.cut = 1_000_000
    _code(get)
    server.data, server.etag = os.urandom(2_000_000), '"v2"'
    assert _code(get) == "library.download.error.hash" and os.listdir(d) == []
    assert get(h=_sha(server.data)).read_bytes() == server.data
    # 이어받기를 모르는 서버
    server.ranges, server.cut = False, 500_000
    sha2 = _sha(server.data)
    (d / f"{sha2}.zip").unlink()
    _code(lambda: get(h=sha2))
    assert get(h=sha2).read_bytes() == server.data
    # 이용자를 알 수 있는 머리글을 보내지 않는다
    assert {k.lower() for k in server.log[-1][2]} <= {"host", "user-agent", "accept-encoding", "connection", "range", "if-range"}
    assert server.log[-1][2]["User-Agent"] == "SONARIA"


def test_download_refuses_unsafe_sources(tmp_path, server):
    d, sha = tmp_path / "d", _sha(server.data)
    get = lambda u, h=sha, c=server.ctx: download(u, h, d, context=c, timeout=10)  # noqa: E731
    for u in ("http://127.0.0.1/x", "ftp://a/b", "file:///etc/passwd", "https://", "https://u:p@host/x", "https://a b/x", "https://[::1/x", ""):
        assert _code(lambda: check_url(u)) == "library.download.error.url"
    assert _code(lambda: get(server.base + "/plain")) == "library.download.error.url"      # http로 돌려보냄
    assert _code(lambda: get(server.base + "/none")) == "library.download.error.server"
    assert _code(lambda: get(server.base + "/pack.zip", "abc")) == "library.download.error.sha256"
    assert _code(lambda: get(server.base + "/pack.zip", sha, None)) == "library.download.error.connect"  # 믿을 수 없는 인증서
    assert get(server.base + "/moved").is_file()


# ---------------------------------------------------------------- 화면: 받기 → 배정 → 저장 → 이동 → 다시 잇기 → 제거
def test_pack_ui_workflow(qapp, make_window, tmp_path, native, server, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from sonaria.core.strings import tr

    ctx, win = make_window(start_engine=False)
    assert win.create_project(tmp_path / "프로젝트", "팩") is not None
    win.add_track()
    tid = win.session.doc.track_order[-1]
    win._on_track_selected(tid)
    lib = win.library_ui
    ld = lib.show()
    ld.btn_packs.click()
    ui, d = lib.packs, lib.packs.dlg
    assert _wait(qapp, lambda: not ui.handle.active and not d.busy)
    ui.set_folder(str(tmp_path / "설치 자리"))
    assert ctx.settings.data.library_dir and str(tmp_path / "설치 자리") in d.folder.text()
    z = _pack(tmp_path)
    server.data, ui.ssl_context = z.read_bytes(), server.ctx
    assert not d.btn_download.isEnabled()
    d.url.setText(server.base + "/pack.zip"); d.sha.setText("0" * 64)
    d.btn_download.click()
    assert _wait(qapp, lambda: not d.busy) and d.status.text() == tr("library.download.error.hash") and d.rows == []
    d.sha.setText(_sha(server.data))
    d.btn_download.click()
    assert d.btn_cancel.isEnabled() and not d.btn_install.isEnabled()
    assert _wait(qapp, lambda: not d.busy and len(d.rows) == 1), d.status.text()
    assert d.status.text() == tr("library.pack.installed") and not list((ctx.paths.data / "library" / "downloads").iterdir())
    d.table.selectRow(0)
    d.btn_verify.click()
    assert _wait(qapp, lambda: not d.busy) and d.status.text() == tr("library.pack.verify_ok")

    i = next(i for i, r in enumerate(ld.rows) if r["engine"] == "sfizz")
    ld.table.selectRow(i)
    assert not ld.btn_remove.isEnabled()                            # 팩의 음원은 팩 관리에서만 지운다
    ld.btn_assign.click()
    doc = win.session.doc
    inst = doc.tracks[tid].instrument_id
    assert Path(doc.instruments[inst].source).is_relative_to((tmp_path / "설치 자리").resolve())
    ui.move(d.current(), str(tmp_path / "옮긴 자리"))
    assert _wait(qapp, lambda: not d.busy) and d.status.text() == tr("library.pack.moved_used", count=1)
    assert lib.relink_project() == 1 and Path(doc.instruments[inst].source).is_file()
    win.save()
    assert _wait(qapp, lambda: not win._saving)
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or QMessageBox.No)
    d.table.selectRow(0)
    d.btn_remove.click()
    assert tr("library.pack.remove_used", count=1) in asked[0] and len(d.rows) == 1
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    d.btn_remove.click()
    assert _wait(qapp, lambda: not d.busy and d.rows == []) and ld.rows == [] and _tree(tmp_path / "옮긴 자리") == []
