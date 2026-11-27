"""자체 작성 MIDI fixture 생성기(외부 저작물 없음). 생성물: melody_mono.mid, chords_piano.mid, *.truth.json

  python tests/step0/fixtures/make_fixtures.py
"""
import json
from pathlib import Path

import mido

HERE = Path(__file__).parent
PPQ = 960


def write(name: str, bpm: float, notes: list[tuple[int, int, int, int]], program: int):
    """notes: (start_tick, length_tick, pitch, velocity)"""
    mid = mido.MidiFile(ticks_per_beat=PPQ)
    tr = mido.MidiTrack()
    mid.tracks.append(tr)
    tr.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(bpm), time=0))
    tr.append(mido.Message("program_change", program=program, time=0))
    ev = []
    for s, ln, p, v in notes:
        ev.append((s, 1, mido.Message("note_on", note=p, velocity=v)))
        ev.append((s + ln, 0, mido.Message("note_off", note=p, velocity=0)))
    ev.sort(key=lambda e: (e[0], e[1]))
    now = 0
    for t, _, m in ev:
        tr.append(m.copy(time=t - now))
        now = t
    tr.append(mido.MetaMessage("end_of_track", time=PPQ))
    mid.save(str(HERE / f"{name}.mid"))
    spt = 60.0 / bpm / PPQ
    truth = {"name": name, "bpm": bpm, "ppq": PPQ, "program": program,
             "notes": [{"start_tick": s, "length_tick": ln, "pitch": p, "velocity": v,
                        "onset_s": round(s * spt, 6), "offset_s": round((s + ln) * spt, 6)} for s, ln, p, v in notes],
             "source": "STEP 0 자체 작성(저작권 문제 없음)"}
    (HERE / f"{name}.truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=1), encoding="utf-8")


def melody():
    q, e = PPQ, PPQ // 2
    # D 도리안 선율. 같은 음 반복, 도약, 점음표, 셋잇단 포함. (길이 tick, 음높이)
    seq = [(q, 62), (e, 64), (e, 65), (q, 69), (q + e, 72), (e, 71), (q, 69), (q, 67),
           (e, 65), (e, 65), (e, 64), (e, 62), (2 * q, 69), (q // 3, 72), (q // 3, 74), (q // 3, 76), (q, 77),
           (e, 76), (e, 74), (q, 72), (q, 74), (2 * q, 62)]
    notes, t = [], 0
    for i, (ln, p) in enumerate(seq):
        notes.append((t, int(ln * 0.9), p, 70 + (i * 7) % 40))  # 10% 간격: 레가토 아님
        t += ln
    write("melody_mono", 96.0, notes, 73)  # GM 73 = Flute


def chords():
    q = PPQ
    prog = [[50, 57, 62, 65, 69], [43, 55, 59, 62, 67], [48, 55, 60, 64, 67], [45, 57, 60, 64, 69],
            [46, 53, 58, 62, 65], [41, 53, 57, 60, 65], [43, 55, 58, 62, 67], [45, 57, 61, 64, 69]]
    notes = []
    for i, ch in enumerate(prog):
        for j, p in enumerate(ch):
            notes.append((i * 2 * q, int(2 * q * 0.95), p, 72 if j else 80))
    write("chords_piano", 88.0, notes, 0)


if __name__ == "__main__":
    melody()
    chords()
    print(sorted(p.name for p in HERE.glob("*.mid")))
