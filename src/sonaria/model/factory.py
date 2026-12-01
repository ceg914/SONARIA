"""예제·시험용 프로젝트 생성. 예제 선율은 자체 작성(D 도리안)이다."""
from __future__ import annotations

import random
import uuid

from .document import ProjectDocument, new_document
from .entities import (ChannelStrip, Clip, Instrument, LatencySettings, Marker, Note, NoteExpression, Timing, Track)
from .timebase import KeyPoint, MeterPoint, TempoPoint


def _uid(rng: random.Random) -> str:
    return str(uuid.UUID(int=rng.getrandbits(128), version=4))


def sample_project(name: str = "달빛 숲의 테마", seed: int = 7) -> ProjectDocument:
    rng = random.Random(seed)
    timing = Timing(tempo=(TempoPoint(tick=0, bpm=96.0), TempoPoint(tick=960 * 4 * 8, bpm=88.0)),
                    meter=(MeterPoint(tick=0, numerator=4, denominator=4), MeterPoint(tick=960 * 4 * 12, numerator=3, denominator=4)),
                    key=(KeyPoint(tick=0, tonic="D", mode="dorian"),))
    doc = new_document(name, project_id=_uid(rng), timing=timing)
    insts = [
        Instrument(id=_uid(rng), name="하프(VSCO 2 CE)", engine="sfizz", source_kind="library", source="vsco2ce.harp",
                   version="1.1.0"),
        Instrument(id=_uid(rng), name="플루트(VSCO 2 CE)", engine="sfizz", source_kind="library", source="vsco2ce.flute_ks",
                   version="1.1.0", latency=LatencySettings(per_articulation={"sustain": "vsco_flute_sus_sfizz",
                                                                              "staccato": "vsco_flute_stac_liquidsfz"})),
        Instrument(id=_uid(rng), name="피아노(FluidR3 GM)", engine="fluidsynth", source_kind="library", source="fluidr3.gm",
                   program=0),
    ]
    for i in insts:
        doc.instruments[i.id] = i
    specs = [("하프", "strings", insts[0].id), ("플루트", "woodwinds", insts[1].id), ("피아노", "keys", insts[2].id)]
    bar = 960 * 4
    for idx, (tname, cat, iid) in enumerate(specs):
        t = Track(id=_uid(rng), name=tname, category=cat, instrument_id=iid)
        doc.insert_track(t, idx)
        doc.mix[t.id] = ChannelStrip(track_id=t.id, gain_db=[-4.0, -2.0, -9.0][idx], pan=[-0.3, 0.1, 0.2][idx])
        c = Clip(id=_uid(rng), track_id=t.id, name=f"{tname} A", start_tick=0, length_tick=bar * 8)
        doc.put_clip(c)
        chords = [[62, 65, 69, 72], [60, 64, 67, 72], [58, 62, 65, 69], [60, 64, 67, 72]] * 2
        for b, ch in enumerate(chords):
            if idx == 0:  # 하프: 분산화음
                for j, p in enumerate(ch + [ch[2] + 12, ch[3], ch[1], ch[2]]):
                    doc.put_note(Note(id=_uid(rng), clip_id=c.id, pitch=p, start_tick=b * bar + j * 480, length_tick=960,
                                      velocity=64 + (j * 9) % 30))
            elif idx == 1:  # 플루트: 선율
                mel = [74, 76, 77, 76, 74, 72, 74, 69][b]
                doc.put_note(Note(id=_uid(rng), clip_id=c.id, pitch=mel, start_tick=b * bar, length_tick=bar - 120,
                                  velocity=84, protected=(b == 0)))
            else:  # 피아노: 화음
                for p in ch[:3]:
                    doc.put_note(Note(id=_uid(rng), clip_id=c.id, pitch=p - 12, start_tick=b * bar, length_tick=bar - 60,
                                      velocity=58))
    first = sorted(doc.notes_in_clip(doc.clips_in_track(doc.track_order[0])[0].id), key=lambda n: n.start_tick)[0]
    doc.expressions[first.id] = NoteExpression(note_id=first.id, timing_offset_ms=4.0, length_scale=1.1, velocity=72,
                                               humanize_seed=42)
    doc.markers = {m.id: m for m in [Marker(id=_uid(rng), tick=0, name="도입"), Marker(id=_uid(rng), tick=bar * 4, name="전개")]}
    return doc


def large_project(n_notes: int = 100_000, n_tracks: int = 32, seed: int = 1) -> ProjectDocument:
    """대형 데이터 벤치마크용(S1-07). 트랙마다 클립 하나에 음표를 고르게 나눈다."""
    rng = random.Random(seed)
    doc = new_document(f"대형 시험 {n_notes}", project_id=_uid(rng))
    per = n_notes // n_tracks
    for ti in range(n_tracks):
        t = Track(id=_uid(rng), name=f"트랙 {ti + 1}", category="keys")
        doc.insert_track(t, ti)
        doc.mix[t.id] = ChannelStrip(track_id=t.id)
        cnt = per + (1 if ti < n_notes - per * n_tracks else 0)
        c = Clip(id=_uid(rng), track_id=t.id, start_tick=0, length_tick=max(960, cnt * 240 + 960))
        doc.put_clip(c)
        for k in range(cnt):
            doc.put_note(Note(id=_uid(rng), clip_id=c.id, pitch=36 + (k * 7 + ti) % 60, start_tick=k * 240,
                              length_tick=240, velocity=40 + (k * 13) % 80))
    return doc
