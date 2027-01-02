#!/usr/bin/env python3
"""시험용 합성 악기(사인파)를 만든다: SF2·SF3(FluidSynth) 1개씩, SFZ + WAV(sfizz·liquidsfz) 1개.

음원 파일을 받을 수 없는 CI(Windows·Linux)에서도 FluidSynth·sfizz 경로(로딩, 렌더, 할당 계측, 공유 메모리)를
돌리기 위한 것이다. 소리는 루프된 사인파(약 440 Hz, A4 기준)이고 릴리스는 0.25초다. 실제 악기 결과로 쓰지 않는다.
만든 파일은 커밋하지 않는다(.gitignore의 *.sf2·*.sf3·*.wav).

  python tools/make_test_instruments.py <출력 디렉터리>
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from sonaria.testtone import make_sf2, make_sf3, make_sfz, make_wav  # noqa: E402


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("artifacts/step2/test_instruments")
    out.mkdir(parents=True, exist_ok=True)
    make_sf2(out / "sonaria_test_sine.sf2")
    make_sf3(out / "sonaria_test_sine.sf3")
    make_wav(out / "sonaria_test_sine.wav")
    make_sfz(out / "sonaria_test_sine.sfz", "sonaria_test_sine.wav")
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
