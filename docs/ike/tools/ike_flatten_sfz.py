#!/usr/bin/env python3
"""#include와 #define을 쓰고 FLAC을 담은 패치를, 측정 도구가 읽을 수 있는 SFZ 하나와 WAV 사본으로 푼다. 원본은 건드리지 않는다.

  python docs/ike/tools/ike_flatten_sfz.py <패치.sfz> --out <새 폴더>

- WAV는 바이트를 그대로 옮긴다. 표본만 다시 쓰면 WAV 안의 smpl 청크(루프)가 사라져 이어지는 소리가 끊긴다(TD-72). 1판은 archive/ike_flatten_sfz_v1.py에 있다.
- FLAC은 같은 정밀도(정수 PCM)의 WAV로 옮기고 표본이 같은지 확인한다. FLAC의 riff 블록에 smpl이 있으면 그것도 옮긴다.
- 원본과 사본의 루프가 다르면 멈춘다. 견준 결과는 <새 폴더>/copy_check.json에 남긴다.
"""
import argparse
import json
import re
import shutil
import struct
from pathlib import Path

import numpy as np
import soundfile as sf


def riff_chunks(b: bytes) -> list[tuple[bytes, bytes]]:
    out, i = [], 12
    while i + 8 <= len(b):
        n = struct.unpack("<I", b[i + 4:i + 8])[0]
        out.append((b[i:i + 4], b[i + 8:i + 8 + n]))
        i += 8 + n + (n & 1)
    return out


def smpl_of(p: Path) -> bytes | None:
    """WAV의 smpl 청크, 또는 FLAC의 APPLICATION 'riff' 블록에 든 smpl 청크. 없으면 None."""
    b = p.read_bytes()
    if b[:4] == b"RIFF":
        return next((d for k, d in riff_chunks(b) if k == b"smpl"), None)
    if b[:4] == b"fLaC":
        i = 4
        while True:
            head, n = b[i], int.from_bytes(b[i + 1:i + 4], "big")
            d = b[i + 4:i + 4 + n]
            if head & 127 == 2 and d[:8] == b"riffsmpl":
                return d[12:12 + struct.unpack("<I", d[8:12])[0]]
            i += 4 + n
            if head & 128:
                return None
    return None


def loops_of(smpl: bytes | None) -> list[dict]:
    if not smpl or len(smpl) < 36:
        return []
    n = min(struct.unpack("<I", smpl[28:32])[0], (len(smpl) - 36) // 24)
    return [dict(zip(("type", "start", "end"), struct.unpack("<III", smpl[36 + 24 * k + 4:36 + 24 * k + 16]))) for k in range(n)]


def add_smpl(p: Path, smpl: bytes):
    b = p.read_bytes() + b"smpl" + struct.pack("<I", len(smpl)) + smpl + b"\0" * (len(smpl) & 1)
    p.write_bytes(b[:4] + struct.pack("<I", len(b) - 8) + b[8:])


def copy_sample(src: Path, dst: Path) -> dict:
    """한 녹음을 WAV로 옮기고 표본, 프레임 수, 루프를 견준다."""
    smpl = smpl_of(src)
    if src.read_bytes()[:4] == b"RIFF":
        shutil.copyfile(src, dst)
        how = "그대로"
    else:
        info = sf.info(src)
        x, sr = sf.read(src, dtype="int32", always_2d=True)
        sf.write(dst, x, sr, subtype=info.subtype)
        if smpl:
            add_smpl(dst, smpl)
        how = "변환"
    a, b = (sf.read(q, dtype="int32", always_2d=True) for q in (src, dst))
    if a[1] != b[1] or not np.array_equal(a[0], b[0]):
        raise ValueError(f"표본이 다름: {src}")
    if loops_of(smpl) != loops_of(smpl_of(dst)):
        raise ValueError(f"루프가 다름: {src}")
    return {"how": how, "frames": len(a[0]), "rate": a[1], "loops": loops_of(smpl)}


def expand(p: Path, defs: dict, root: Path) -> str:
    out = []
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        s = re.sub(r"//.*", "", line).strip()
        if m := re.match(r"#define\s+(\$\w+)\s+(\S+)", s):
            defs[m[1]] = m[2]
        elif m := re.match(r'#include\s+"([^"]+)"', s):
            q = root / m[1]
            out.append(expand(q if q.exists() else p.parent / m[1], defs, root))
        elif s:
            for k in sorted(defs, key=len, reverse=True):
                s = s.replace(k, defs[k])
            out.append(s)
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("patch", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    (a.out / "wav").mkdir(parents=True, exist_ok=True)
    text, done, wrong, check = expand(a.patch, {}, a.patch.parent), {}, set(), {}

    def conv(m):
        src = (a.patch.parent / m[1].strip().replace("\\", "/")).resolve()
        if not src.exists():  # 대소문자만 다른 경로
            near = [q for d in src.parent.parent.iterdir() if d.name.lower() == src.parent.name.lower() for q in d.iterdir() if q.name.lower() == src.name.lower()]
            assert len(near) == 1, src
            wrong.add(m[1].strip())
            src = near[0]
        dst = a.out / "wav" / f"{src.parent.parent.name}_{src.stem}.wav".replace("#", "s")
        if dst not in done:
            done[dst], check[dst.name] = src, copy_sample(src, dst)
        elif done[dst] != src:
            raise ValueError(f"사본 이름이 겹침: {done[dst]} / {src}")
        return "sample=wav/" + dst.name

    text = re.sub(r"sample=([^\n]+)", conv, text)
    (a.out / (a.patch.stem.replace(" ", "") + ".sfz")).write_text(text + "\n", encoding="utf-8")
    (a.out / "copy_check.json").write_text(json.dumps({"patch": a.patch.name, "files": check}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(a.patch.name, "루프가 든 파일", sum(bool(v["loops"]) for v in check.values()), "영역", text.count("<region>"), "파일", len(done), "대소문자가 틀린 경로", len(wrong))


if __name__ == "__main__":
    main()
