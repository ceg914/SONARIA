"""TD-25: 프리셋 하나만 읽는 로더의 소리가 전체를 읽던 엔진과 비트 단위로 같은지 프리셋마다 본다.
  python sf_subset_compare.py hash <모듈 폴더> <사운드폰트> <나머지> <나누는 수>   # 한 줄에 "번호 해시 최대값"
"""
import hashlib
import sys

import numpy as np

sys.path.insert(0, sys.argv[2])
import sonaria_native as N  # noqa: E402

path, part, of = sys.argv[3], int(sys.argv[4]), int(sys.argv[5])
hold = N.Engine(48000.0, 4096, 960)
hold.add_track("hold", "fluidsynth", path, 0, 0, 16, True, "standard")     # 샘플 캐시를 붙들어 둔다
nums = sorted({n for n, _ in hold.tracks()[0]["info"]["presets"]})
KEYS = (24, 36, 38, 42, 48, 60, 67, 72, 84, 96)
for num in nums[part::of]:
    e = N.Engine(48000.0, 4096, 960)
    t = e.add_track("t", "fluidsynth", path, num // 128, num % 128, 256, True, "standard")
    ev = [(0, t, "cc", 0, 1, 90), (0, t, "cc", 0, 2, 100)]     # CC2로 음량을 정하는 음색이 있다
    for i, k in enumerate(KEYS):
        on, vel = i * 240, (30, 64, 100, 127)[i % 4]
        ev += [(on, t, "on", 0, k, vel), (on + 400, t, "off", 0, k, 0)]
    e.set_events(sorted(ev, key=lambda x: x[0]))
    e.play()
    x = np.ascontiguousarray(e.render_chunk(48000 * 2, 512, [])[0])
    e.shutdown()
    print(num, hashlib.sha256(x.tobytes()).hexdigest()[:24], round(float(np.abs(x).max()), 5), flush=True)
hold.shutdown()
