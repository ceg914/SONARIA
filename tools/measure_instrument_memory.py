#!/usr/bin/env python3
"""같은 악기를 N개 트랙에 올렸을 때의 메모리(S2-09a·S2-09e). 별도 프로세스에서 한 설정만 재고 JSON 한 줄을 낸다.

  python tools/measure_instrument_memory.py same <kind> <path> <program> <N> [--preload KB]
  python tools/measure_instrument_memory.py mix <N>      # STEP 0.5 벤치마크처럼 8종 패치를 순환
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "prototypes" / "step0" / "python"))
os.environ.setdefault("OMP_NUM_THREADS", "1")

from bench_step1 import current_rss_mb, peak_rss_mb  # noqa: E402


def main() -> int:
    from sonaria.engine import native as N

    mod, _ = N.load()
    if mod is None:
        print(json.dumps({"error": "엔진 없음"}))
        return 1
    e = mod.Engine(48000.0, 4096, 960)
    base = current_rss_mb()
    t0 = time.perf_counter()
    loaded = []
    if sys.argv[1] == "same":
        kind, path, prog, n = sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5])
        for i in range(n):
            loaded.append(e.add_track(f"t{i}", kind, path, 0, prog, 256, False, "standard"))
    else:
        import step0_common as C

        n = int(sys.argv[2])
        patches = [("fluidsynth", str(C.SF2_FLUIDR3), 0), ("fluidsynth", str(C.SF2_FLUIDR3), 48), ("fluidsynth", str(C.SF2_FLUIDR3), 19),
                   ("fluidsynth", str(C.SF3_MUSESCORE), 48), ("sfizz", str(C.SFZ_HARP), 0), ("sfizz", str(C.SFZ_FLUTE_KS), 0),
                   ("liquidsfz", str(C.SFZ_HARP), 0), ("liquidsfz", str(C.SFZ_FLUTE_KS), 0)]
        avail = mod.available_backends()
        patches = [p for p in patches if Path(p[1]).is_file() and p[0] in avail]
        for i in range(n):
            kind, path, prog = patches[i % len(patches)]
            loaded.append(e.add_track(f"t{i}", kind, path, 0, prog, 256, False, "standard"))
    load_s = time.perf_counter() - t0
    time.sleep(1.0)  # sfizz 백그라운드 로더가 미리 읽기를 끝내도록
    after = current_rss_mb()
    peak = peak_rss_mb()
    e.shutdown()
    print(json.dumps({"tracks": len(loaded), "rss_base_mb": round(base, 1), "rss_after_mb": round(after, 1),
                      "rss_increase_mb": round(after - base, 1), "peak_rss_mb": round(peak, 1), "load_s": round(load_s, 2)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
