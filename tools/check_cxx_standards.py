#!/usr/bin/env python3
"""C++ 표준 격리 확인: SONARIA 엔진 소스는 C++20, sfizz와 sfizz 백엔드는 C++17로 컴파일되는지 compile_commands.json으로 검사."""
import json
import re
import sys
from pathlib import Path


def std_of(cmd: str) -> str | None:
    m = re.search(r"-std=(?:gnu|c)\+\+(\d+)|[/-]std:c\+\+(\d+|latest)", cmd)
    return (m.group(1) or m.group(2)) if m else None


def main(path: str) -> int:
    entries = json.loads(Path(path).read_text())
    want = {}
    info: dict = {}
    problems = []
    for e in entries:
        f = e["file"].replace("\\", "/")
        if f.endswith((".c", ".S", ".s", ".asm")):
            continue  # C·어셈블리 소스는 C++ 표준과 무관
        cmd = e.get("command") or " ".join(e.get("arguments", []))
        s = std_of(cmd)
        if "/native/engine/backend_sfizz.cpp" in f or "/native/engine/backend_common.cpp" in f:
            want[f] = ("17", s)
        elif "/native/engine/" in f or "/native/bindings/" in f or "/native/tests/" in f:
            want[f] = ("20", s)
        elif "/src/sfizz/" in f:  # sfizz 본체: C++17이어야 한다
            want.setdefault("sfizz 본체(src/sfizz, 대표)", ("17", s))
            if s != "17":
                problems.append(f"{f}: sfizz 본체가 C++{s}")
        elif "/sfizz" in f:  # sfizz에 딸린 외부 라이브러리: 자체 지정 표준을 그대로 기록만 한다
            info.setdefault(s, 0)
            info[s] += 1
    for f, (w, s) in sorted(want.items()):
        ok = s == w
        print(f"{'OK ' if ok else 'BAD'} C++{s} (기대 {w}) {f}")
        if not ok:
            problems.append(f)
    if info:
        print("sfizz 외부 의존 소스의 표준(정보):", {f"C++{k}": v for k, v in sorted(info.items(), key=str)})
    if not any(w == "17" and "sfizz" in f for f, (w, _) in want.items()):
        print("참고: sfizz 소스가 빌드에 없음(SONARIA_SFIZZ_SOURCE_DIR 미지정)")
    print("결과:", "PASS" if not problems else f"FAIL {problems[:5]}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
