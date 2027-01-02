"""음원 파일을 읽어 실제로 든 것만 적는다. 읽어서 알 수 없는 값은 None(미확인)이다. 소리는 내지 않는다."""
from __future__ import annotations

import re
import struct
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ..core.errors import SonariaError

SF_EXT, SFZ_EXT = (".sf2", ".sf3"), (".sfz",)
SUPPORTED = SF_EXT + SFZ_EXT
AUDIO_EXT = (".wav", ".flac", ".ogg", ".aif", ".aiff")
MAX_SFZ_BYTES = 16 * 1024 * 1024


class ScanError(SonariaError):
    pass


@dataclass(frozen=True)
class PatchInfo:
    name: str
    engine: str
    bank: int = 0
    program: int = 0
    key_low: int | None = None
    key_high: int | None = None
    keyswitches: tuple[tuple[int, str], ...] = ()   # (건반, 이름). 파일에 이름이 없으면 ""
    velocity_layers: int | None = None              # 한 건반에 겹치는 세기 구간 수의 최댓값
    ccs: tuple[int, ...] | None = None              # 파일이 이름을 적은 CC
    looped: bool | None = None
    keyswitch_default: int | None = None            # sw_default. 적히지 않았으면 None

    def caps(self) -> dict:
        d = asdict(self)
        for k in ("name", "engine", "bank", "program"):
            d.pop(k)
        return d


@dataclass(frozen=True)
class ScanResult:
    patches: tuple[PatchInfo, ...]
    samples: tuple[str, ...] = ()                   # 파일 기준 상대 경로(SFZ)
    missing_samples: tuple[str, ...] = ()
    warnings: tuple[str, ...] = field(default=())   # 문자열 키


def scan_file(path: Path, inside: Path | None = None) -> ScanResult:
    """inside를 주면 SFZ가 그 폴더 밖의 파일을 가리킬 때 거절한다(팩 설치)."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext not in SUPPORTED:
        raise ScanError("library.error.unsupported", ext=ext or "-")
    if not path.is_file():
        raise ScanError("library.error.not_found", path=str(path))
    return _scan_sf(path) if ext in SF_EXT else _scan_sfz(path, inside)


# ---------------------------------------------------------------- SF2·SF3
def _scan_sf(path: Path) -> ScanResult:
    size = path.stat().st_size
    with open(path, "rb") as f:
        head = f.read(12)
        if len(head) < 12 or head[:4] != b"RIFF" or head[8:] != b"sfbk":
            raise ScanError("library.error.not_soundfont")
        if struct.unpack("<I", head[4:8])[0] + 8 > size:
            raise ScanError("library.error.truncated")
        phdr = None
        while phdr is None:
            h = f.read(8)
            if len(h) < 8:
                raise ScanError("library.error.truncated")
            cid, n = h[:4], struct.unpack("<I", h[4:])[0]
            if f.tell() + n > size:
                raise ScanError("library.error.truncated")
            if cid == b"LIST" and f.read(4) == b"pdta":
                end = f.tell() + n - 4
                while f.tell() + 8 <= end:
                    c, m = struct.unpack("<4sI", f.read(8))
                    if f.tell() + m > end:
                        raise ScanError("library.error.truncated")
                    if c == b"phdr":
                        phdr = f.read(m)
                        break
                    f.seek(m + (m & 1), 1)
                else:
                    raise ScanError("library.error.truncated")
            else:
                f.seek(n - (4 if cid == b"LIST" else 0), 1)
                if n & 1:       # 홀수 크기 뒤에는 채움 바이트가 오지만, MuseScore의 SF3처럼 생략한 파일도 있다
                    here = f.tell()
                    f.seek(here if f.read(4) == b"LIST" else here + 1)
    out = []
    for i in range(0, len(phdr) - 38 * 2 + 1, 38):  # 마지막 레코드는 끝 표시(EOP)
        raw, prog, bank = struct.unpack_from("<20sHH", phdr, i)
        name = raw.split(b"\0")[0].decode("latin-1").strip() or f"{bank}:{prog}"
        if prog > 127 or bank > 16383:
            continue
        out.append(PatchInfo(name, "fluidsynth", bank, prog))
    if not out:
        raise ScanError("library.error.no_presets")
    return ScanResult(tuple(sorted(out, key=lambda p: (p.bank, p.program))))


# ---------------------------------------------------------------- SFZ
_OPC = re.compile(r"([A-Za-z_][\w]*)=(.*?)(?=\s+[A-Za-z_]\w*=|\s*$)")
_NOTE = re.compile(r"^([a-gA-G])([#b]?)(-?\d+)$")
_SEMI = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}


def key_number(v: str) -> int | None:
    """건반 번호 또는 음이름(c4 = 60)."""
    v = v.strip()
    m = _NOTE.match(v)
    if m:
        return _SEMI[m[1].lower()] + {"": 0, "#": 1, "b": -1}[m[2]] + (int(m[3]) + 1) * 12
    try:
        return int(v)
    except ValueError:
        return None


def _within(p: Path, inside: Path | None) -> None:
    if inside is not None and not p.resolve().is_relative_to(Path(inside).resolve()):
        raise ScanError("library.error.outside")


def _sfz_text(path: Path, root: Path, defines: dict[str, str], depth: int = 0, inside: Path | None = None) -> str:
    if depth > 16:
        raise ScanError("library.error.sfz_include")
    if path.stat().st_size > MAX_SFZ_BYTES:
        raise ScanError("library.error.sfz_too_big")
    text = re.sub(r"/\*.*?\*/", "", path.read_bytes().decode("utf-8", errors="replace"), flags=re.S)
    out = []
    for ln in text.splitlines():
        ln = ln.split("//")[0]
        m = re.match(r"\s*#define\s+(\$\w+)\s+(\S+)", ln)
        if m:
            defines[m[1]] = m[2]
            continue
        m = re.match(r'\s*#include\s+"([^"]+)"', ln)
        if m:
            inc = root / m[1].replace("\\", "/")
            _within(inc, inside)
            if not inc.is_file():
                raise ScanError("library.error.sfz_include")
            out.append(_sfz_text(inc, root, defines, depth + 1, inside))
            continue
        for k in sorted(defines, key=len, reverse=True):
            ln = ln.replace(k, defines[k])
        out.append(ln)
    return "\n".join(out)


def _scan_sfz(path: Path, inside: Path | None = None) -> ScanResult:
    root = path.parent
    text = _sfz_text(path, root, {}, 0, inside)
    levels = ("global", "master", "group", "region")
    scope: dict[str, dict[str, str]] = {k: {} for k in (*levels, "control")}
    regions: list[dict[str, str]] = []
    cur = None

    def close():
        if cur == "region":
            r: dict[str, str] = {}
            for k in levels:
                for name, v in scope[k].items():
                    if name == "key":  # key는 아래 단계에서 lokey·hikey를 덮는다
                        r.update(lokey=v, hikey=v)
                    r[name] = v
            r["_path"] = scope["control"].get("default_path", "")
            regions.append(r)

    pos = 0
    for m in [*re.finditer(r"<(\w+)>", text), None]:
        body = text[pos:m.start() if m else len(text)]
        if cur in scope:
            for ln in body.splitlines():
                scope[cur].update((k, v.strip()) for k, v in _OPC.findall(ln.strip()))
        close()
        if m is None:
            break
        cur, pos = m[1], m.end()
        if cur in levels:
            for k in levels[levels.index(cur):]:
                scope[k] = {}
    regions = [r for r in regions if r.get("sample")]
    if not regions:
        raise ScanError("library.error.sfz_no_regions")

    samples, missing, warnings = {}, {}, set()
    lo, hi, vel, labels, sw = 128, -1, {}, {}, None
    ccs = {int(k[8:]) for k in scope["control"] if re.fullmatch(r"label_cc\d+", k)}
    for r in regions:
        s = r["sample"].replace("\\", "/")
        if not s.startswith("*"):  # *sine 같은 내장 파형은 파일이 아니다
            rel = r["_path"].replace("\\", "/") + s
            if rel not in samples and rel not in missing:
                _within(root / rel, inside)
                (samples if (root / rel).is_file() else missing)[rel] = True
            if s.lower().endswith((".aif", ".aiff")):
                warnings.add("library.warn.aiff")  # TD-34
        a, b = key_number(r.get("lokey", "0")), key_number(r.get("hikey", "127"))
        if a is None or b is None or a < 0 or b < a:
            continue
        lo, hi = min(lo, a), max(hi, min(127, b))
        if r.get("trigger", "attack") == "attack":
            v = (r.get("lovel", "0"), r.get("hivel", "127"))
            for k in range(a, min(127, b) + 1):
                vel.setdefault((k, r.get("sw_last", "")), set()).add(v)
        if "sw_last" in r and (k := key_number(r["sw_last"])) is not None:
            labels[k] = r.get("sw_label") or labels.get(k) or scope["control"].get(f"label_key{k}", "")
            sw = True
    loops = {r.get("loop_mode") for r in regions}
    base = next((k for r in regions if "sw_default" in r and (k := key_number(r["sw_default"])) is not None), None)
    if missing:
        warnings.add("library.warn.missing_samples")
    info = PatchInfo(path.stem, "sfizz", key_low=lo if hi >= 0 else None, key_high=hi if hi >= 0 else None,
                     keyswitches=tuple(sorted(labels.items())) if sw else (),
                     velocity_layers=max((len(v) for v in vel.values()), default=None), ccs=tuple(sorted(ccs)) or None,
                     looped=True if loops & {"loop_continuous", "loop_sustain"} else None, keyswitch_default=base if sw else None)
    return ScanResult((info,), tuple(sorted(samples)), tuple(sorted(missing)), tuple(sorted(warnings)))
