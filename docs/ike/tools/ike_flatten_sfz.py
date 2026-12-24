#!/usr/bin/env python3
"""#include와 #define을 쓰고 FLAC을 담은 패치를, 측정 도구가 읽을 수 있는 SFZ 하나와 WAV 사본으로 푼다. 원본은 건드리지 않는다.

  python docs/ike/tools/ike_flatten_sfz.py <패치.sfz> --out <새 폴더>

FLAC → WAV는 같은 정밀도(정수 PCM)로 옮기고 표본이 같은지 확인한다. 루프 위치는 SFZ에 적힌 값을 그대로 쓴다.
"""
import argparse
import re
from pathlib import Path

import numpy as np
import soundfile as sf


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
    text, done, wrong = expand(a.patch, {}, a.patch.parent), {}, set()

    def conv(m):
        src = (a.patch.parent / m[1].strip()).resolve()
        if not src.exists():  # 대소문자만 다른 경로
            near = [q for d in src.parent.parent.iterdir() if d.name.lower() == src.parent.name.lower() for q in d.iterdir() if q.name.lower() == src.name.lower()]
            assert len(near) == 1, src
            wrong.add(m[1].strip())
            src = near[0]
        dst = a.out / "wav" / f"{src.parent.parent.name}_{src.stem}.wav".replace("#", "s")
        if dst not in done:
            info = sf.info(src)
            x, sr = sf.read(src, dtype="int32", always_2d=True)
            sf.write(dst, x, sr, subtype=info.subtype)
            assert np.array_equal(sf.read(dst, dtype="int32", always_2d=True)[0], x), src
            done[dst] = src
        return "sample=wav/" + dst.name

    text = re.sub(r"sample=([^\n]+)", conv, text)
    (a.out / (a.patch.stem.replace(" ", "") + ".sfz")).write_text(text + "\n", encoding="utf-8")
    print(a.patch.name, "영역", text.count("<region>"), "파일", len(done), "대소문자가 틀린 경로", len(wrong))


if __name__ == "__main__":
    main()
