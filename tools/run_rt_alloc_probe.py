#!/usr/bin/env python3
"""오디오 처리 경로 무할당 확인(STEP 0.5). build/step0/rt_alloc_probe를 백엔드 × 조건으로 돌려 RT_ALLOC_R1을 기록한다.

조건:
  base      : 보정 끔, 단일 스레드, 1트랙(STEP 0과 같은 조건)
  ilc       : 보정 표(0~100 ms) 켬, 2마디 루프, 0.7초마다 재생 중 탐색
  ilc_par4  : ilc + 4트랙 + 처리 스레드 4개(작업 스레드 할당도 집계)
판정: 모든 실행에서 첫 1초 이후 할당 0, 양성 대조군(실행 파일 내부·공유 라이브러리 내부 할당)이 0보다 큼.
Linux(glibc) 전용.

  python tools/run_rt_alloc_probe.py
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "prototypes" / "step0" / "python"))
import step0_common as C  # noqa: E402

PROBE = C.BUILD / "rt_alloc_probe"
BACKENDS = [
    ("testpulse", "testpulse", "", 0),
    ("fluidsynth_sf2", "fluidsynth", C.SF2_FLUIDR3, 0),
    ("fluidsynth_sf3", "fluidsynth", C.SF3_MUSESCORE, 0),
    ("sfizz_harp", "sfizz", C.SFZ_HARP, 0),
    ("liquidsfz_harp", "liquidsfz", C.SFZ_HARP, 0),
    ("sfizz_flute", "sfizz", C.SFZ_FLUTE_KS, 0),
    ("liquidsfz_flute", "liquidsfz", C.SFZ_FLUTE_KS, 0),
]
MODES = {"base": (0, 1, 1), "ilc": (1, 1, 1), "ilc_par4": (1, 4, 4)}
SECONDS, BLOCK = 20, 256


def main():
    if not PROBE.is_file():
        C.record("RT_ALLOC_R1", "BLOCKED", {"reason": f"{PROBE} 없음(Linux 빌드 필요)"})
        raise SystemExit(1)
    runs, ok = [], True
    for label, kind, path, prog in BACKENDS:
        if path and not Path(path).is_file():
            runs.append({"backend": label, "status": "BLOCKED: 음원 없음"})
            ok = False
            continue
        for mode, (ilc, threads, tracks) in MODES.items():
            cmd = [str(PROBE), kind, str(path) or "-", str(prog), str(SECONDS), str(BLOCK), str(ilc), str(threads), str(tracks)]
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
            line = [ln for ln in p.stdout.splitlines() if ln.startswith("{")]
            if p.returncode != 0 or not line:
                runs.append({"backend": label, "mode": mode, "error": p.stderr[-500:]})
                ok = False
                continue
            r = json.loads(line[-1])
            r.update(backend=label, mode=mode)
            passed = r["mallocs_after_first_second"] == 0 and r["control_mallocs_own"] > 0
            if kind == "fluidsynth":
                passed &= r["control_mallocs_shared_lib"] > 0
            if threads > 1:  # 작업 스레드 계측 대조군: 스레드마다 hook이 불리고 일부러 한 할당이 잡혀야 함
                passed &= r["worker_hook_starts"] == threads - 1 and r["control_mallocs_worker"] >= threads - 1
            r["pass"] = passed
            ok &= passed
            runs.append(r)
            print(label, mode, "after1s", r["mallocs_after_first_second"], "first1s", r["mallocs_first_second"],
                  "threads", r["threads"], "preroll", r["preroll_samples"], "late", r["late_dispatches"], "worker ctl", r["control_mallocs_worker"],
                  "PASS" if passed else "FAIL")
    C.record("RT_ALLOC_R1", "PASS" if ok else "FAIL",
             {"runs": runs, "seconds": SECONDS, "block": BLOCK, "modes": {k: dict(zip(("ilc", "threads", "tracks"), v)) for k, v in MODES.items()},
              "criterion": "첫 1초 이후 오디오 스레드·작업 스레드 malloc/calloc/realloc/memalign 0회, 양성 대조군 > 0(작업 스레드 대조군 포함)",
              "note": "첫 1초 할당은 백엔드 초기화성(STEP 0과 같은 방식으로 따로 집계). glibc 가로채기라 Windows에서는 실행 불가",
              "command": "python tools/run_rt_alloc_probe.py"})
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
