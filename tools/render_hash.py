"""네이티브 엔진 변경 전후 비교: 세 백엔드 × 1·4스레드 × 재생·탐색·반복·뮤트의 24개 렌더 SHA-256.
사용: python tools/render_hash.py <sonaria_native가 있는 빌드 폴더> → JSON 출력."""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
import sonaria_native as m  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SF = next(p for p in map(Path, ("/usr/share/sounds/sf2/FluidR3_GM.sf2", "/usr/share/sounds/sf3/default-GM.sf3")) if p.exists())
SFZ = next(iter(sorted((Path.home() / "step0-samples").rglob("Harp.sfz"))), None)
out = {"_sfz": SFZ.name if SFZ else None, "_sf2": SF.name}
for kind, path in (("testpulse", ""), ("fluidsynth", str(SF)), ("sfizz", str(SFZ) if SFZ else "")):
    for mode in ("play", "seek", "loop", "mute"):
        for th in (1, 4):
            if kind == "sfizz" and not SFZ:
                continue
            e = m.Engine(48000.0, 4096, 960)
            if th > 1:
                e.set_worker_threads(th)
            ids = [e.add_track(f"t{i}", kind, path, 0, [0, 40, 73][i] if kind == "fluidsynth" else 0, 64, True, "standard") for i in range(3)]
            evs = []
            for i, t in enumerate(ids):
                for b in range(16):
                    k = 50 + i * 7 + b % 12
                    evs += [(b * 480 + i * 11, t, "on", 0, k, 60 + b * 4), (b * 480 + 400, t, "off", 0, k, 0)]
                e.set_track_gain_db(t, -3.0 * i)
                e.set_track_pan(t, 0.4 * (i - 1))
            e.set_events(evs)
            if mode == "mute":
                e.set_track_mute(ids[1], True)
            if mode == "seek":
                e.seek_tick(1500)
            if mode == "loop":
                e.set_loop_ticks(960, 2880, True)
            e.play()
            h = hashlib.sha256(e.render_chunk(144000, 512)[0].tobytes()).hexdigest()
            out[f"{kind}/{mode}/{th}"] = h
            e.shutdown()
print(json.dumps(out, indent=1))
