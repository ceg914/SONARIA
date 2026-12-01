"""회귀 시험(STEP 0.5에서 발견): 같은 블록에서 note off 다음 패닉이 오면 FluidSynth 발음이 릴리스로 남던 결함."""
import numpy as np
import pytest

import step0_common as C


@pytest.mark.parametrize("kind,path", [("fluidsynth", C.SF2_FLUIDR3), ("sfizz", C.SFZ_HARP), ("liquidsfz", C.SFZ_HARP)])
def test_noteoff_then_panic_same_block(fc, kind, path):
    if not path.is_file() or kind not in fc.available_backends():
        pytest.skip("음원 또는 백엔드 없음")
    e = fc.Engine(48000.0, 4096, 960)
    t = e.add_track("x", kind, str(path), 0, 0, 64, True)
    e.live_note(t, 59, 127, True)
    e.render(28800, 512)
    e.live_note(t, 59, 0, False)
    e.panic()
    g = e.render(1280, 512)
    voices = e.tracks()[0]["active_voices"]
    e.shutdown()
    assert float(np.abs(g).max()) == 0.0 and voices == 0
