"""ENGINE-S1: 오프라인 렌더의 SHA-256. 사용: render_hash.py <sonaria_native가 있는 폴더> <합성 SFZ를 만들 폴더>
수정 전과 후의 모듈로 각각 돌려 같은 해시인지 본다."""
import hashlib, json, math, struct, sys, wave
from pathlib import Path

sys.path.insert(0, sys.argv[1])
import sonaria_native as native  # noqa: E402

d = Path(sys.argv[2]); d.mkdir(parents=True, exist_ok=True)
with wave.open(str(d / "a.wav"), "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(48000)
    w.writeframes(b"".join(struct.pack("<h", int(12000 * math.sin(2 * math.pi * 440 * i / 48000) * math.exp(-i / 60000))) for i in range(96000)))
(d / "a.sfz").write_text("<region> sample=a.wav pitch_keycenter=69 lokey=0 hikey=127 ampeg_release=0.2\n")
SETS = {
    "testpulse": [("testpulse", "", 0)],
    "fluidsynth": [("fluidsynth", "/usr/share/sounds/sf2/FluidR3_GM.sf2", p) for p in (0, 40, 48, 73)],
    "sfizz": [("sfizz", str(d / "a.sfz"), 0)],
}

def run(patches, threads, seek=0, loop=False, mute=False):
    e = native.Engine(48000.0, 4096, 960)
    ids = [e.add_track(f"t{i}", *patches[i % len(patches)][:2], 0, patches[i % len(patches)][2], 128, True, "standard") for i in range(8)]
    ev = []
    for t in ids:
        for b in range(8):
            for k in (0, 4, 7):
                key = 48 + (t * 5 + b * 2 + k) % 36
                ev += [(b * 960 + t * 3, t, "on", 0, key, 60 + (b * 7 + t) % 60), (b * 960 + 800, t, "off", 0, key, 0)]
    e.set_events(ev)
    for t in ids:
        e.set_track_pan(t, -1.0 + (t % 9) * 0.25)
        e.set_track_gain_db(t, -12.0 + 2.0 * (t % 4))
    if mute:
        e.set_track_mute(ids[1], True)
    if loop:
        e.set_loop_ticks(0, 1920, True)
    if seek:
        e.seek_tick(seek)
    e.set_worker_threads(threads)
    e.play()
    x = e.render(48000 * 4, 256).tobytes()
    e.stop()                      # 정지 뒤 잔음 구간도 해시에 넣는다
    x += e.render(48000, 256).tobytes()
    assert e.shutdown()
    return hashlib.sha256(x).hexdigest()

out = {}
for name, p in SETS.items():
    for label, kw in {"play": {}, "seek": {"seek": 1920}, "loop": {"loop": True}, "mute": {"mute": True}}.items():
        for th in (1, 4):
            out[f"{name}/{label}/{th}"] = run(p, th, **kw)
print(json.dumps(out, indent=0))
