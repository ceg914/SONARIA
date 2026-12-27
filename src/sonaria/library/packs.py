"""음원 팩의 설치·제거·이동·검사. 팩은 pack.json과 파일이 든 zip이다.

- 설치: 임시 폴더에 풀며 크기와 SHA-256을 확인하고, 악기를 읽어 본 뒤 폴더 이름을 한 번에 바꾼다. 그 전에 실패하거나 취소하면 임시 폴더만 지운다.
- 자리: 설치 폴더/<팩 ID>/<버전>. 버전이 다르면 나란히 둔다. 이전 버전을 쓰는 프로젝트의 음원이 바뀌지 않게 하려는 것이다.
- 이동과 제거는 할 일을 색인에 먼저 적는다(packs.op). 중간에 꺼지면 recover()가 끝내거나 되돌린다.
- 이름은 어느 운영체제에서 만들었든 Windows 규칙으로 검사한다. 팩에 없는 파일이 설치 폴더에 있으면 지우지 않고 멈춘다.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import socket
import stat
import threading
import time
import unicodedata
import uuid
import zipfile
import zlib
from contextlib import closing
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..core.fsutil import fsync_dir, write_bytes_durable
from ..storage.lock import pid_alive
from .index import LibraryError, LibraryIndex, _samples_digest
from .scan import SUPPORTED, scan_file

MANIFEST = "pack.json"
MAX_MANIFEST = 32 * 1024 * 1024
MAX_PATH = 160
MAX_FILES = 200_000
_CHUNK = 1 << 20
_HOST = hashlib.sha256(socket.gethostname().encode()).hexdigest()[:8]
_BAD = re.compile(r'[\x00-\x1f\x7f<>:"|?*\\]')
_RESERVED = re.compile(r"^(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³]|conin\$|conout\$)$")
_JUNK = {"thumbs.db", "desktop.ini", ".ds_store"}


class PackError(LibraryError):
    pass


class PackFile(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    path: str
    size: int = Field(ge=0, le=1 << 40)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class PackInstrument(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    path: str
    target: str = Field(default="", max_length=64)   # 목표 악기 ID(resources/instrument_targets.json). 만든 사람이 적은 값이다


class PackManifest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    schema_version: Literal[1]
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,47}$")
    version: str = Field(pattern=r"^[0-9][0-9a-z.+-]{0,23}$")
    name: str = Field(min_length=1, max_length=128)
    license: str = Field(default="", max_length=256)
    source_url: str = Field(default="", max_length=1024)
    redistribution: Literal["unknown", "allowed", "denied"] = "unknown"
    files: list[PackFile] = Field(min_length=1, max_length=MAX_FILES)
    instruments: list[PackInstrument] = Field(min_length=1)

    @property
    def key(self) -> str:
        return f"{self.id}@{self.version}"

    @property
    def total(self) -> int:
        return sum(f.size for f in self.files)


# ---------------------------------------------------------------- 이름과 매니페스트
def _fold(p: str) -> str:
    return unicodedata.normalize("NFC", p).casefold()


def check_path(p: str) -> None:
    """팩 안의 상대 경로. 폴더를 벗어나거나 Windows에서 다른 이름이 되는 것은 거절한다."""
    ok = bool(p) and len(p.encode("utf-16-le", "surrogatepass")) // 2 <= MAX_PATH and not _BAD.search(p)
    for part in p.split("/"):
        ok = ok and part not in ("", ".", "..") and part == part.rstrip(". ") and part == part.lstrip(" ")
        ok = ok and not _RESERVED.match(_fold(part.split(".")[0].rstrip()))
    try:
        p.encode("utf-8")
    except UnicodeEncodeError:
        ok = False
    if not ok:
        raise PackError("library.pack.error.path", path=ascii(p)[:120])


def parse_manifest(raw: bytes) -> PackManifest:
    try:
        m = PackManifest.model_validate(json.loads(raw.decode("utf-8")))
    except (ValueError, RecursionError, ValidationError) as e:
        where = ".".join(map(str, e.errors()[0]["loc"])) if isinstance(e, ValidationError) else MANIFEST
        raise PackError("library.pack.error.manifest", where=where) from e
    if m.version != m.version.rstrip("."):
        raise PackError("library.pack.error.manifest", where="version")
    files: dict[str, str] = {}
    dirs: set[str] = set()
    for f in m.files:
        check_path(f.path)
        k = _fold(f.path)
        if k in files or k == MANIFEST:
            raise PackError("library.pack.error.same_name", path=f.path)
        files[k] = f.path
        while "/" in k:
            k = k.rsplit("/", 1)[0]
            dirs.add(k)
    if both := dirs & set(files):
        raise PackError("library.pack.error.same_name", path=files[min(both)])
    if MANIFEST in dirs:
        raise PackError("library.pack.error.same_name", path=MANIFEST)
    names = {f.path for f in m.files}
    for i in m.instruments:
        if i.path not in names or Path(i.path).suffix.lower() not in SUPPORTED:
            raise PackError("library.pack.error.manifest", where=i.path)
    return m


def build_pack(folder: Path, out: Path, **meta) -> PackManifest:
    """폴더로 팩을 만든다. 시험과 팩 제작에 쓴다. meta는 매니페스트의 나머지 칸이다."""
    folder = Path(folder)
    ps = sorted(p for p in folder.rglob("*") if p.is_file())
    files = [{"path": p.relative_to(folder).as_posix(), "size": p.stat().st_size, "sha256": _hash(p)} for p in ps]
    meta.setdefault("instruments", [{"path": f["path"]} for f in files if Path(f["path"]).suffix.lower() in SUPPORTED])
    raw = json.dumps({"schema_version": 1, **meta, "files": files}, ensure_ascii=False, indent=1).encode()
    m = parse_manifest(raw)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(MANIFEST, raw)
        for f, p in zip(files, ps):
            z.write(p, f["path"])
    return m


# ---------------------------------------------------------------- 파일 도구
def _hash(path: Path, tick=None) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(_CHUNK):
            if tick is not None:
                tick(len(b))
            h.update(b)
    return h.hexdigest()


def _private(root: Path, kind: str) -> Path:
    return root / f".{kind}-{_HOST}-{os.getpid()}-{uuid.uuid4().hex[:8]}"


def _drop(path: Path) -> None:
    """지우지 못해도 다음 시작 때 recover()가 다시 지운다."""
    shutil.rmtree(path, ignore_errors=True)


def _prune(folder: Path, root: Path) -> None:
    try:
        if folder != root:
            folder.rmdir()
    except OSError:
        pass


class PackStore:
    def __init__(self, index: LibraryIndex, root: Path):
        self.index, self.root = index, Path(root).resolve()
        self._op = threading.RLock()

    # ------------------------------------------------------------ 조회
    def _rows(self, where: str = "", args=()) -> list[dict]:
        with self.index._lock, closing(self.index._connect()) as c:
            return [dict(r) for r in c.execute(f"SELECT * FROM packs {where} ORDER BY id, version", args)]

    def get(self, key: str) -> dict:
        r = self._rows("WHERE key=?", (key,))
        if not r:
            raise PackError("library.pack.error.unknown")
        return r[0]

    def packs(self) -> list[dict]:
        out = self._rows()
        for r in out:
            r["present"] = (Path(r["path"]) / MANIFEST).is_file()
        return out

    def _exec(self, sql: str, args=()) -> None:
        with self.index._lock, closing(self.index._connect()) as c, c:
            c.execute(sql, args)

    @staticmethod
    def manifest(folder: Path) -> PackManifest:
        try:
            return parse_manifest((Path(folder) / MANIFEST).read_bytes())
        except OSError as e:
            raise PackError("library.pack.error.folder_missing", path=str(folder)) from e

    # ------------------------------------------------------------ 설치
    def install(self, archive: Path, token=None, progress=None) -> tuple[str, bool]:
        """(팩 키, 새로 설치했는지). 실패하면 설치 폴더와 색인이 설치 전과 같다."""
        with self._op:
            try:
                with zipfile.ZipFile(archive) as z:
                    return self._install(z, token, progress)
            except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError) as e:
                raise PackError("library.pack.error.damaged") from e

    def _install(self, z: zipfile.ZipFile, token, progress) -> tuple[str, bool]:
        entries: dict[str, zipfile.ZipInfo] = {}
        for i in z.infolist():
            name = i.orig_filename                     # filename은 Windows에서 역슬래시가 바뀐 값이다
            if name in entries:
                raise PackError("library.pack.error.same_name", path=ascii(name)[:120])
            kind = stat.S_IFMT(i.external_attr >> 16)
            if i.flag_bits & 1 or kind not in (0, stat.S_IFREG, stat.S_IFDIR):
                raise PackError("library.pack.error.entry", path=ascii(name)[:120])
            check_path(name[:-1] if name.endswith("/") else name)
            if not name.endswith("/"):
                entries[name] = i
        if MANIFEST not in entries or entries[MANIFEST].file_size > MAX_MANIFEST:
            raise PackError("library.pack.error.manifest", where=MANIFEST)
        with z.open(entries[MANIFEST]) as f:
            raw = f.read(MAX_MANIFEST + 1)
        m = parse_manifest(raw)
        if odd := set(entries) ^ ({f.path for f in m.files} | {MANIFEST}):
            raise PackError("library.pack.error.listing", path=min(odd)[:120])

        sha = hashlib.sha256(raw).hexdigest()
        old = self._rows("WHERE key=?", (m.key,))
        if old and old[0]["manifest_sha256"] != sha:
            raise PackError("library.pack.error.same_version", name=m.name, version=m.version)
        if old and (Path(old[0]["path"]) / MANIFEST).is_file():
            return m.key, False
        final = self.root / m.id / m.version
        if final.exists():
            raise PackError("library.pack.error.exists", path=str(final))
        self.root.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(self.root).free < m.total + 64 * _CHUNK:
            raise PackError("library.pack.error.space", need=f"{m.total / 1e6:.0f}")

        tmp = _private(self.root, "tmp")
        try:
            tick = _ticker(m.total, token, progress)
            for f in m.files:
                self._extract(z, entries[f.path], f, tmp / f.path, tick)
            write_bytes_durable(tmp / MANIFEST, raw)
            self._check_instruments(m, tmp)
            if token is not None:
                token.check()
            final.parent.mkdir(exist_ok=True)
            os.replace(tmp, final)
        except BaseException:
            _drop(tmp)
            _prune(final.parent, self.root)
            raise
        fsync_dir(final.parent)
        try:
            self._register(m, sha, final)
        except BaseException:
            self._forget(m.key)
            _drop(final)
            _prune(final.parent, self.root)
            raise
        return m.key, True

    @staticmethod
    def _extract(z, info, f: PackFile, dst: Path, tick) -> None:
        dst.parent.mkdir(parents=True, exist_ok=True)
        h, left = hashlib.sha256(), f.size
        with z.open(info) as src, open(dst, "xb") as out:
            while b := src.read(_CHUNK):
                left -= len(b)
                if left < 0:                            # 적힌 크기보다 크게 풀리는 압축은 여기서 멈춘다
                    break
                h.update(b)
                out.write(b)
                tick(len(b))
            out.flush()
            os.fsync(out.fileno())
        if left or h.hexdigest() != f.sha256:
            raise PackError("library.pack.error.hash", path=f.path)

    @staticmethod
    def _check_instruments(m: PackManifest, folder: Path) -> None:
        for i in m.instruments:
            s = scan_file(folder / i.path, inside=folder)
            if s.missing_samples:
                raise PackError("library.pack.error.missing_sample", path=i.path, sample=s.missing_samples[0])

    def _register(self, m: PackManifest, sha: str, folder: Path) -> None:
        for i in m.instruments:
            self.index.register(folder / i.path, pack_id=m.key, target=i.target, license=m.license, source_url=m.source_url,
                                redistribution=m.redistribution)
        self._exec("INSERT OR REPLACE INTO packs(key,id,version,name,path,manifest_sha256,size,license,source_url,redistribution,installed,op)"
                   " VALUES(?,?,?,?,?,?,?,?,?,?,?,'')",
                   (m.key, m.id, m.version, m.name, str(folder), sha, m.total, m.license, m.source_url, m.redistribution, time.time()))

    # ------------------------------------------------------------ 검사
    def verify(self, key: str, token=None, progress=None) -> list[str]:
        """설치 뒤 바뀌거나 사라진 파일."""
        folder = Path(self.get(key)["path"])
        m = self.manifest(folder)
        tick, bad = _ticker(m.total, token, progress), []
        for f in m.files:
            p = folder / f.path
            if not p.is_file() or p.stat().st_size != f.size or _hash(p, tick) != f.sha256:
                bad.append(f.path)
        return bad

    # ------------------------------------------------------------ 제거
    def _extras(self, folder: Path, m: PackManifest) -> list[str]:
        known = {f.path for f in m.files} | {MANIFEST}
        return [r for p in sorted(folder.rglob("*")) if not p.is_dir() or p.is_symlink()
                if (r := p.relative_to(folder).as_posix()) not in known and p.name.lower() not in _JUNK]

    def remove(self, key: str) -> None:
        with self._op:
            row = self.get(key)
            folder = Path(row["path"])
            if (folder / MANIFEST).is_file():           # 목록이 없으면 무엇이 팩의 파일인지 알 수 없어 색인에서만 뺀다
                if extra := self._extras(folder, self.manifest(folder)):
                    raise PackError("library.pack.error.extra", count=len(extra), first=extra[0])
                self._exec("UPDATE packs SET op=? WHERE key=?", (json.dumps({"op": "remove"}), key))
                trash = _private(folder.parent.parent, "trash")
                try:
                    os.replace(folder, trash)           # 다른 프로그램이 파일을 잡고 있으면 여기서 실패하고 아무것도 바뀌지 않는다
                except OSError:
                    self._exec("UPDATE packs SET op='' WHERE key=?", (key,))
                    raise
                _drop(trash)
                _prune(folder.parent, folder.parent.parent)
            self._forget(key)

    def _forget(self, key: str) -> None:
        """색인에서 팩을 뺀다. 같은 음원이 다른 버전의 팩에도 있으면 그 파일로 잇는다."""
        others = [r for r in self._rows("WHERE key<>?", (key,)) if (Path(r["path"]) / MANIFEST).is_file()]
        with self.index._lock, closing(self.index._connect()) as c, c:
            for f in c.execute("SELECT * FROM files WHERE pack_id=?", (key,)).fetchall():
                new = next((x for r in others if (x := self._same(Path(r["path"]), f)) is not None), None)
                if new is None:
                    c.execute("DELETE FROM files WHERE id=?", (f["id"],))
                else:
                    c.execute("UPDATE files SET path=?, pack_id=? WHERE id=?",
                              (str(new), next(r["key"] for r in others if new.is_relative_to(r["path"])), f["id"]))
            c.execute("DELETE FROM packs WHERE key=?", (key,))

    def _same(self, folder: Path, f) -> Path | None:
        m = self.manifest(folder)
        listed = {i.path for i in m.instruments}
        for x in m.files:
            p = folder / x.path
            if x.sha256 == f["sha256"] and x.path in listed and p.is_file() and _samples_digest(p, scan_file(p)) == f["samples_digest"]:
                return p
        return None

    # ------------------------------------------------------------ 이동
    def move(self, key: str, new_root: Path, token=None, progress=None) -> Path:
        """다른 설치 폴더로 옮긴다. 같은 디스크면 이름만 바꾸고, 다르면 복사해 SHA-256을 확인한 뒤 원래 것을 지운다."""
        with self._op:
            new_root = Path(new_root).resolve()
            row = self.get(key)
            old = Path(row["path"])
            m = self.manifest(old)
            dst = new_root / m.id / m.version
            if dst == old:
                return dst
            if dst.exists() or dst.is_relative_to(old):
                raise PackError("library.pack.error.exists", path=str(dst))
            if extra := self._extras(old, m):
                raise PackError("library.pack.error.extra", count=len(extra), first=extra[0])
            if token is not None:
                token.check()
            dst.parent.mkdir(parents=True, exist_ok=True)
            self._exec("UPDATE packs SET op=? WHERE key=?", (json.dumps({"op": "move", "to": str(dst)}), key))
            try:
                copied = self._relocate(m, old, dst, token, progress)
            except BaseException:
                self._exec("UPDATE packs SET op='' WHERE key=?", (key,))
                _prune(dst.parent, new_root)
                raise
            self._commit_move(key, old, dst, copied)
            _prune(old.parent, old.parent.parent)
            return dst

    @staticmethod
    def _rename(a: Path, b: Path) -> bool:
        try:
            os.rename(a, b)
            return True
        except OSError as e:
            import errno

            if e.errno == errno.EXDEV or getattr(e, "winerror", 0) == 17:   # 다른 디스크
                return False
            raise

    def _relocate(self, m: PackManifest, old: Path, dst: Path, token, progress) -> bool:
        if self._rename(old, dst):
            return False
        root = dst.parent.parent
        if shutil.disk_usage(root).free < m.total + 64 * _CHUNK:
            raise PackError("library.pack.error.space", need=f"{m.total / 1e6:.0f}")
        tmp = _private(root, "tmp")
        try:
            tick = _ticker(2 * m.total, token, progress)
            for f in m.files:
                p = tmp / f.path
                p.parent.mkdir(parents=True, exist_ok=True)
                with open(old / f.path, "rb") as a, open(p, "xb") as b:
                    while d := a.read(_CHUNK):
                        b.write(d)
                        tick(len(d))
                    b.flush()
                    os.fsync(b.fileno())
                if _hash(p, tick) != f.sha256:
                    raise PackError("library.pack.error.hash", path=f.path)
            write_bytes_durable(tmp / MANIFEST, (old / MANIFEST).read_bytes())
            os.replace(tmp, dst)
        except BaseException:
            _drop(tmp)
            raise
        fsync_dir(dst.parent)
        return True

    def _commit_move(self, key: str, old: Path, dst: Path, copied: bool) -> None:
        op = json.dumps({"op": "clean", "old": str(old)}) if copied else ""
        with self.index._lock, closing(self.index._connect()) as c, c:
            for f in c.execute("SELECT id, path FROM files WHERE pack_id=?", (key,)).fetchall():
                if Path(f["path"]).is_relative_to(old):
                    c.execute("UPDATE files SET path=? WHERE id=?", (str(dst / Path(f["path"]).relative_to(old)), f["id"]))
            c.execute("UPDATE packs SET path=?, op=? WHERE key=?", (str(dst), op, key))
        if copied:
            self._clean(key, old)

    def _clean(self, key: str, old: Path) -> None:
        if old.is_dir():
            trash = _private(old.parent.parent, "trash")
            try:
                os.replace(old, trash)
            except OSError:
                return                                  # op가 남아 다음 시작 때 다시 지운다
            _drop(trash)
        self._exec("UPDATE packs SET op='' WHERE key=?", (key,))

    # ------------------------------------------------------------ 복구
    def recover(self) -> dict:
        """시작할 때 한 번. 꺼진 프로세스가 남긴 임시 폴더를 지우고, 하다 만 이동·제거를 끝낸다. 색인에 없는 팩은 다시 올린다."""
        out = {"cleaned": 0, "finished": [], "adopted": [], "failed": []}
        with self._op:
            for r in self._rows("WHERE op<>''"):
                op, here = json.loads(r["op"]), Path(r["path"])
                if op["op"] == "move" and not here.exists() and (Path(op["to"]) / MANIFEST).is_file():
                    self._commit_move(r["key"], here, Path(op["to"]), False)
                elif op["op"] == "move":                # 색인이 가리키는 원래 폴더가 온전하다. 복사본은 버린다
                    if here.is_dir() and Path(op["to"]).is_dir():
                        _drop(Path(op["to"]))
                    self._exec("UPDATE packs SET op='' WHERE key=?", (r["key"],))
                elif op["op"] == "clean":
                    self._clean(r["key"], Path(op["old"]))
                elif here.is_dir():
                    self.remove(r["key"])
                else:
                    self._forget(r["key"])
                out["finished"].append(r["key"])
            roots = {self.root} | {Path(r["path"]).parent.parent for r in self._rows()}
            for root in roots:
                if root.is_dir():
                    for p in root.iterdir():
                        t = re.match(rf"^\.(tmp|trash)-{_HOST}-(\d+)-[0-9a-f]{{8}}$", p.name)
                        if t and not pid_alive(int(t[2])):
                            _drop(p)
                            out["cleaned"] += 1
            keys = {r["key"] for r in self._rows()}
            for f in sorted(self.root.glob(f"*/*/{MANIFEST}")) if self.root.is_dir() else []:
                if f.parent.parent.name.startswith("."):
                    continue
                try:
                    raw = f.read_bytes()
                    m = parse_manifest(raw)
                    if m.key not in keys and (m.id, m.version) == (f.parent.parent.name, f.parent.name):
                        self._check_instruments(m, f.parent)
                        self._register(m, hashlib.sha256(raw).hexdigest(), f.parent)
                        out["adopted"].append(m.key)
                except (LibraryError, OSError) as e:
                    out["failed"].append((str(f.parent), getattr(e, "message", type(e).__name__)))
        return out


def _ticker(total: int, token, progress):
    done = 0

    def tick(n: int) -> None:
        nonlocal done
        done += n
        if token is not None:
            token.check()
        if progress is not None:
            progress(done / total if total else 1.0)
    return tick
