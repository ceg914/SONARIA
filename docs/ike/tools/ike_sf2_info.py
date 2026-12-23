#!/usr/bin/env python3
"""SoundFont(SF2)의 음색 하나가 어떤 샘플로 되어 있는지 파일에서 읽는다. 렌더하지 않는다.

  python -I docs/ike/tools/ike_sf2_info.py /usr/share/sounds/sf2/FluidR3_GM.sf2 --program 71 [--bank 0] [--out 결과.json]

SF3(샘플이 Ogg로 눌린 형식)도 같은 구조라 이름과 건반 범위까지 읽는다. 샘플 길이는 SF2만 맞다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

KEY, VEL, INST, SAMPLE, MODES = 43, 44, 41, 53, 54
SIZE = {"phdr": 38, "pbag": 4, "pgen": 4, "inst": 22, "ibag": 4, "igen": 4, "shdr": 46}
text = lambda b: b.split(b"\0")[0].decode("latin-1").strip()  # noqa: E731


def chunks(b: bytes) -> dict:
    """이름 → 내용. LIST 안까지 편다. 소리 데이터(smpl)는 건너뛴다."""
    out, todo = {}, [(12, len(b))]
    while todo:
        i, end = todo.pop()
        while i + 8 <= end:
            name, n = b[i:i + 4].decode("latin-1"), struct.unpack("<I", b[i + 4:i + 8])[0]
            if name == "LIST":
                todo.append((i + 12, i + 8 + n))
            elif name != "smpl":
                out[name] = b[i + 8:i + 8 + n]
            i += 8 + n
            i += n % 2 and b[i:i + 1] == b"\0"  # 홀수 길이 뒤의 채움 바이트. 채우지 않은 파일(SF3)도 있다
    return out


def rows(c: dict, name: str) -> list[bytes]:
    return [c[name][i:i + SIZE[name]] for i in range(0, len(c[name]), SIZE[name])]


def zones(bags, gens, first, last):
    """묶음마다 {생성기 번호: 값}. 대상이 없는 첫 묶음은 전체 설정이다."""
    out = []
    for b in range(first, last):
        a, z = struct.unpack("<H", bags[b][:2])[0], struct.unpack("<H", bags[b + 1][:2])[0]
        out.append({struct.unpack("<H", g[:2])[0]: g[2:4] for g in gens[a:z]})
    return out


def inspect(path: Path, program: int, bank: int = 0) -> dict:
    b = path.read_bytes()
    c = chunks(b)
    ph, pb, pg, ins, ib, ig, sh = (rows(c, k) for k in SIZE)
    k = next(i for i, r in enumerate(ph[:-1]) if struct.unpack("<HH", r[20:24]) == (program, bank))
    regions, default = [], {}
    for z in zones(pb, pg, *(struct.unpack("<H", ph[j][24:26])[0] for j in (k, k + 1))):
        if INST not in z:
            continue
        i = struct.unpack("<H", z[INST])[0]
        base = {}
        for y in zones(ib, ig, *(struct.unpack("<H", ins[j][20:22])[0] for j in (i, i + 1))):
            if SAMPLE not in y:
                base = y
                continue
            y = {**default, **base, **y}
            s = sh[struct.unpack("<H", y[SAMPLE])[0]]
            start, end, _, _, rate, root = struct.unpack("<5IB", s[20:41])
            lo, hi = y.get(KEY, b"\0\x7f")
            plo, phi = z.get(KEY, b"\0\x7f")
            regions.append({"instrument": text(ins[i][:20]), "sample": text(s[:20]), "keys": [max(lo, plo), min(hi, phi)], "velocities": list(y.get(VEL, b"\0\x7f")), "root": root,
                            "rate": rate, "seconds": round((end - start) / rate, 2), "looped": struct.unpack("<H", y.get(MODES, b"\0\0"))[0] & 1 == 1})
    names = sorted({r["sample"] for r in regions})
    return {"file": str(path), "sha256": hashlib.sha256(b).hexdigest(), "bank": bank, "program": program, "preset": text(ph[k][:20]), "font_info": {n: text(c[n]) for n in ("INAM", "IENG", "ICOP") if n in c},
            "samples": len(names), "sample_names": names, "keys": [min(r["keys"][0] for r in regions), max(r["keys"][1] for r in regions)],
            "velocity_layers": len({tuple(r["velocities"]) for r in regions}), "looped_regions": sum(r["looped"] for r in regions), "regions": regions}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("font", type=Path)
    ap.add_argument("--program", type=int, required=True)
    ap.add_argument("--bank", type=int, default=0)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    d = inspect(a.font, a.program, a.bank)
    if a.out:
        a.out.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in d.items() if k != "regions"}, ensure_ascii=False))
