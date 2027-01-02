#!/usr/bin/env python3
"""근사 역수 명령(rcpps, rsqrtps 계열)이 든 함수를 찾는다. 이 명령의 아래쪽 비트는 CPU 제조사마다 다르다.

  python tools/windows/find_approx_ops.py build/win   # dumpbin이 PATH에 있어야 한다
"""
import collections
import re
import subprocess
import sys
from pathlib import Path

OP = re.compile(r"\s(v?r(?:cp|sqrt)(?:14|28)?[ps]s)\s")
LABEL = re.compile(r"^(\S.*):\s*$")


def main() -> int:
    root = Path(sys.argv[1])
    for f in [*sorted(root.rglob("*.obj")), *sorted(root.rglob("sonaria_native*.pyd"))]:
        if f.suffix == ".obj" and "fizz" not in str(f).lower() and "sonaria" not in str(f).lower():
            continue
        p = subprocess.Popen(["dumpbin", "/nologo", "/disasm:nobytes", str(f)], stdout=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
        fn, hits = "?", collections.Counter()
        for line in p.stdout:
            if m := LABEL.match(line):
                fn = m[1]
            elif m := OP.search(line):
                hits[(fn if f.suffix == ".obj" else "전체", m[1])] += 1
        p.wait()
        for (name, op), n in hits.most_common(40):
            print(f"{f.relative_to(root)} | {name[:160]} | {op} x{n}")
    print("끝")
    return 0


if __name__ == "__main__":
    sys.exit(main())
