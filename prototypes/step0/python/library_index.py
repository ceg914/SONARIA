"""STEP 0 악기 라이브러리 인덱스 PoC(SQLite). 원본 음원은 읽기만 한다.

- 등록: 파일 SHA-256(스트리밍), 크기, 수정 시각, 형식, 엔진, 출처/라이선스 메타데이터
- 중복: 같은 해시를 가진 다른 경로
- 누락: 등록 경로에 파일이 없음
- 재연결: 새 루트 아래에서 해시(+파일명)가 같은 파일을 찾아 경로 갱신
- PatchCapabilities: 실제 파일을 분석해 얻은 값만 기록, 모르면 "unknown"
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from pathlib import Path

import step0_common as C

SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
  id INTEGER PRIMARY KEY,
  instrument_id TEXT NOT NULL,
  pack TEXT, role TEXT NOT NULL,           -- role: patch(SF2/SF3/SFZ 본체) | sample | license
  path TEXT NOT NULL, rel_path TEXT, size INTEGER, mtime REAL, sha256 TEXT NOT NULL,
  format TEXT, engine TEXT, source_url TEXT, license TEXT,
  status TEXT NOT NULL DEFAULT 'ok',      -- ok | missing | relinked
  registered REAL
);
CREATE INDEX IF NOT EXISTS files_sha ON files(sha256);
CREATE TABLE IF NOT EXISTS capabilities (
  instrument_id TEXT PRIMARY KEY, json TEXT NOT NULL
);
"""


class LibraryIndex:
    def __init__(self, db_path: Path):
        self.db = sqlite3.connect(str(db_path))
        self.db.executescript(SCHEMA)

    def register(self, instrument_id: str, path: Path, role: str, *, pack=None, root: Path | None = None,
                 fmt=None, engine=None, source_url=None, license=None) -> dict:
        path = Path(path).resolve()
        st = path.stat()
        h = C.sha256(path)
        rel = str(path.relative_to(root.resolve())) if root else None
        self.db.execute("INSERT INTO files(instrument_id,pack,role,path,rel_path,size,mtime,sha256,format,engine,source_url,license,registered)"
                        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (instrument_id, pack, role, str(path), rel, st.st_size, st.st_mtime, h, fmt, engine, source_url, license, time.time()))
        self.db.commit()
        return {"path": str(path), "sha256": h, "size": st.st_size}

    def duplicates(self) -> list[tuple[str, list[str]]]:
        rows = self.db.execute("SELECT sha256, group_concat(path, '|') FROM files GROUP BY sha256 HAVING count(*) > 1").fetchall()
        return [(h, p.split("|")) for h, p in rows]

    def scan_missing(self) -> list[str]:
        missing = []
        for fid, p in self.db.execute("SELECT id, path FROM files").fetchall():
            if not Path(p).is_file():
                missing.append(p)
                self.db.execute("UPDATE files SET status='missing' WHERE id=?", (fid,))
        self.db.commit()
        return missing

    def relink(self, search_root: Path) -> dict:
        """누락 파일을 search_root 아래에서 찾는다. 이름이 같은 후보만 해시를 계산한다(대용량 대비)."""
        by_name: dict[str, list[Path]] = {}
        for p in Path(search_root).rglob("*"):
            if p.is_file():
                by_name.setdefault(p.name.lower(), []).append(p)
        fixed, unresolved = [], []
        for fid, path, h in self.db.execute("SELECT id, path, sha256 FROM files WHERE status='missing'").fetchall():
            hit = None
            for cand in by_name.get(Path(path).name.lower(), []):
                if C.sha256(cand) == h:
                    hit = cand.resolve()
                    break
            if hit:
                self.db.execute("UPDATE files SET path=?, status='relinked' WHERE id=?", (str(hit), fid))
                fixed.append((path, str(hit)))
            else:
                unresolved.append(path)
        self.db.commit()
        return {"relinked": fixed, "unresolved": unresolved}

    def verify_hashes(self) -> list[str]:
        bad = []
        for p, h in self.db.execute("SELECT path, sha256 FROM files WHERE status != 'missing'").fetchall():
            if C.sha256(Path(p)) != h:
                bad.append(p)
        return bad

    def set_capabilities(self, instrument_id: str, caps: dict) -> None:
        self.db.execute("INSERT OR REPLACE INTO capabilities VALUES(?,?)", (instrument_id, json.dumps(caps, ensure_ascii=False)))
        self.db.commit()

    def capabilities(self, instrument_id: str) -> dict:
        r = self.db.execute("SELECT json FROM capabilities WHERE instrument_id=?", (instrument_id,)).fetchone()
        return json.loads(r[0]) if r else {}


# ---------------------------------------------------------------- SFZ 분석(가벼운 파서: 실제 엔진 지원 여부와 별개)
_OP = re.compile(r"([A-Za-z0-9_]+)=([^\s<]+(?:\s+(?![A-Za-z0-9_]+=)[^\s<]+)*)")
NOTE_NAMES = {"c": 0, "c#": 1, "db": 1, "d": 2, "d#": 3, "eb": 3, "e": 4, "f": 5, "f#": 6, "gb": 6, "g": 7, "g#": 8,
              "ab": 8, "a": 9, "a#": 10, "bb": 10, "b": 11}


def _key(v: str) -> int:
    v = v.strip().lower()
    if v.lstrip("-").isdigit():
        return int(v)
    m = re.fullmatch(r"([a-g][#b]?)(-?\d+)", v)
    if not m:
        raise ValueError(v)
    return (int(m.group(2)) + 1) * 12 + NOTE_NAMES[m.group(1)]  # SFZ 관례: c4 = 60


def sfz_capabilities(sfz: Path) -> dict:
    """region 단위로 key/vel 범위, 키스위치, 루프·CC opcode 사용 여부를 집계한다."""
    text = re.sub(r"//[^\n]*", "", sfz.read_text(encoding="utf-8", errors="replace"))
    regions, cur_hdr, inherited, region = [], None, {}, None
    used_ops: set[str] = set()
    for tok in re.split(r"(<[a-z_]+>)", text):
        if re.fullmatch(r"<[a-z_]+>", tok):
            if region is not None:
                regions.append(region)
                region = None
            cur_hdr = tok
            if tok in ("<global>", "<control>", "<master>"):
                inherited = {}
            elif tok == "<group>":
                inherited = {k: v for k, v in inherited.items() if k.startswith("sw_")}
            if tok == "<region>":
                region = dict(inherited)
            continue
        for k, v in _OP.findall(tok):
            used_ops.add(k)
            if region is not None:
                region[k] = v
            else:
                inherited[k] = v
    if region is not None:
        regions.append(region)
    lo, hi, vel_layers, sw = 127, 0, set(), {}
    for r in regions:
        try:
            lk = _key(r.get("lokey", r.get("key", "0")))
            hk = _key(r.get("hikey", r.get("key", "127")))
        except ValueError:
            continue
        lo, hi = min(lo, lk), max(hi, hk)
        vel_layers.add((int(r.get("lovel", 0)), int(r.get("hivel", 127))))
        if "sw_last" in r:
            sw[_key(r["sw_last"])] = r.get("sw_label", "")
    loop_ops = sorted(o for o in used_ops if o.startswith("loop"))
    cc_ops = sorted(o for o in used_ops if re.search(r"cc\d+|_oncc|_cc", o))
    return {
        "source": "sfz 파일 정적 분석(엔진 지원 여부는 엔진 로드 결과로 별도 확인)",
        "regions": len(regions),
        "key_range": [lo, hi] if regions else "unknown",
        "velocity_layers": sorted(vel_layers),
        "keyswitches": {str(k): v for k, v in sorted(sw.items())},
        "articulations": sorted(set(sw.values())) if sw else [],
        "loop_opcodes": loop_ops or "없음(샘플 파일 내부 루프 여부는 미확인)",
        "cc_opcodes": cc_ops,
        "round_robin": any(o in used_ops for o in ("lorand", "hirand", "seq_length")),
        "legato": "unknown",
        "vibrato_control": "unknown",
        "adsr_editable": "unknown",
        "opcodes_used": sorted(used_ops),
    }


def _sf2_pdta(path: Path) -> dict[str, bytes]:
    """RIFF sfbk에서 LIST pdta 청크만 읽는다(샘플 데이터는 건너뜀). SF3도 pdta 구조는 같다."""
    import struct

    with open(path, "rb") as f:
        riff, size, form = struct.unpack("<4sI4s", f.read(12))
        if riff != b"RIFF" or form != b"sfbk":
            raise ValueError("SF2/SF3 파일이 아닙니다")
        body = None
        while f.tell() < 8 + size:
            pos = f.tell()
            hdr = f.read(8)
            if len(hdr) < 8:
                break
            cid, csz = struct.unpack("<4sI", hdr)
            if cid != b"LIST" and pos > 12:  # sfbk 최상위에는 LIST(INFO/sdta/pdta)만 온다
                # 홀수 크기 청크 뒤 패딩 바이트를 생략한 파일(MuseScore SF3에서 확인): 1바이트 앞에서 다시 읽는다
                f.seek(pos - 1)
                cid, csz = struct.unpack("<4sI", f.read(8))
            if cid == b"LIST":
                ltype = f.read(4)
                if ltype == b"pdta":
                    body = f.read(csz - 4)
                    break
                f.seek(csz - 4 + (csz & 1), 1)
            else:
                f.seek(csz + (csz & 1), 1)
    if body is None:
        raise ValueError("pdta 청크 없음")
    subs, o = {}, 0
    while o + 8 <= len(body):
        cid, csz = struct.unpack_from("<4sI", body, o)
        subs[cid.decode("ascii")] = body[o + 8:o + 8 + csz]
        o += 8 + csz + (csz & 1)
    return subs


def sf2_capabilities(sf2: Path, bank: int, program: int) -> dict:
    """SF2/SF3 프리셋 zone의 key/velocity 범위. 프리셋 zone 범위와 악기 zone 범위의 교집합을 쓴다."""
    import struct

    try:
        s = _sf2_pdta(Path(sf2))
    except (OSError, ValueError, struct.error) as e:
        return {"key_range": "unknown", "velocity_layers": "unknown", "note": f"파싱 실패: {e}"}
    rec = lambda name, fmt, n: [struct.unpack_from(fmt, s[name], i) for i in range(0, len(s[name]) - n + 1, n)]
    phdr = rec("phdr", "<20sHHHIII", 38)
    pbag, pgen = rec("pbag", "<HH", 4), rec("pgen", "<HH", 4)
    inst = rec("inst", "<20sH", 22)
    ibag, igen = rec("ibag", "<HH", 4), rec("igen", "<HH", 4)
    KEY, VEL, INST, SAMPLE = 43, 44, 41, 53

    def gens(bags, gen_list, b):
        return {op: amt for op, amt in gen_list[bags[b][0]:bags[b + 1][0]]}

    def rng(g, op):
        return (g[op] & 0xFF, g[op] >> 8) if op in g else (0, 127)

    for i in range(len(phdr) - 1):  # 마지막은 EOP 종결 레코드
        name, prog, bnk, bag0 = phdr[i][0], phdr[i][1], phdr[i][2], phdr[i][3]
        if bnk != bank or prog != program:
            continue
        zones, vels, samples, c4 = [], set(), 0, {}
        for b in range(bag0, phdr[i + 1][3]):
            pg = gens(pbag, pgen, b)
            if INST not in pg:
                continue  # 전역 zone
            pk, pv = rng(pg, KEY), rng(pg, VEL)
            j = pg[INST]
            for k in range(inst[j][1], inst[j + 1][1]):
                ig = gens(ibag, igen, k)
                if SAMPLE not in ig:
                    continue
                ik, iv = rng(ig, KEY), rng(ig, VEL)
                lo, hi = max(pk[0], ik[0]), min(pk[1], ik[1])
                vlo, vhi = max(pv[0], iv[0]), min(pv[1], iv[1])
                if lo <= hi and vlo <= vhi:
                    zones.append((lo, hi))
                    vels.add((vlo, vhi))
                    samples += 1
                    if lo <= 60 <= hi:
                        c4.setdefault((vlo, vhi), set()).add(ig[SAMPLE])
        pname = name.split(b"\0")[0].decode("latin-1")
        if not zones:
            return {"preset_name": pname, "key_range": "unknown", "velocity_layers": "unknown"}
        return {"preset_name": pname, "key_range": [min(z[0] for z in zones), max(z[1] for z in zones)],
                "velocity_layers": sorted(vels), "sample_zones": samples,
                "distinct_sample_sets_at_key60": len({frozenset(v) for v in c4.values()}),
                "source": "SF2/SF3 pdta 정적 분석(자체 파서)"}
    return {"key_range": "unknown", "note": "프리셋 없음"}


def snapshot(paths: list[Path]) -> dict[str, tuple]:
    """원본 무변경 확인용: (크기, 수정 시각 ns, 해시)."""
    out = {}
    for p in paths:
        st = os.stat(p)
        out[str(p)] = (st.st_size, st.st_mtime_ns, C.sha256(p))
    return out
