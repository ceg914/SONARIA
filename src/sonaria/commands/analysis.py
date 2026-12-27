"""참고 음원과 분석 결과의 명령(STEP 6). 분석 추정값과 사용자가 고친 값은 따로 둔다. 적용은 한 번에 되돌린다."""
from __future__ import annotations

import math
from dataclasses import dataclass

from ..analysis.result import AnalysisResult
from ..model.entities import (AnalysisItem, Asset, ChannelStrip, ChordPoint, Clip, Instrument, KeyPoint, MeterPoint, Note, Track, new_id)
from ..model.timebase import BPM_MAX, BPM_MIN, TONICS, MeterMap, TempoMap, TempoPoint
from .base import Command, CompositeCommand, Problems
from .edits import AddClip, AddTrack, SetTiming
from .harmony import SetChords, chord_name, parse_chord

EDIT_KEYS = ("bpm", "downbeat", "meter", "key", "chords")
Losses = list[tuple[str, dict]]


class PutAnalysis(Command):
    """분석 기록을 더하거나 고친 값을 바꾼다."""
    label_key = "cmd.put_analysis"

    def __init__(self, item: AnalysisItem):
        self.item = item

    def run(self, doc, tx):
        xs = doc.extensions.analysis
        new = tuple(self.item if a.id == self.item.id else a for a in xs) if any(a.id == self.item.id for a in xs) else (*xs, self.item)
        tx.set_attr("extensions", doc.extensions.model_copy(update={"analysis": new}))


class RemoveAnalysis(Command):
    label_key = "cmd.remove_analysis"

    def __init__(self, item_id: str):
        self.item_id = item_id

    def validate(self, doc, policy) -> Problems:
        return [] if any(a.id == self.item_id for a in doc.extensions.analysis) else [("error.analysis.missing_item", {})]

    def run(self, doc, tx):
        tx.set_attr("extensions", doc.extensions.model_copy(update={"analysis": tuple(a for a in doc.extensions.analysis if a.id != self.item_id)}))


class ImportAudio(Command):
    """프로젝트 폴더에 복사한 음원을 자산으로 등록하고 오디오 트랙에 놓는다."""
    label_key = "cmd.import_audio"

    def __init__(self, asset: Asset, name: str, seconds: float, start_tick: int = 0):
        self.asset, self.name, self.seconds, self.start = asset, name[:128] or "audio", seconds, start_tick
        self.track = Track(id=new_id(), name=self.name, kind="audio", category="source_audio")
        self.clip_id = new_id()

    def label_params(self):
        return {"name": self.name}

    def run(self, doc, tx):
        if self.asset.id not in doc.assets:
            tx.put_in("assets", self.asset.id, self.asset)
        tm = TempoMap(list(doc.timing.tempo))
        end = tm.seconds_to_tick(tm.tick_to_seconds(self.start) + self.seconds)
        tx.insert_track(self.track, len(doc.track_order))
        tx.put_in("mix", self.track.id, ChannelStrip(track_id=self.track.id))
        tx.put_clip(Clip(id=self.clip_id, track_id=self.track.id, name=self.name, start_tick=self.start, length_tick=max(1, end - self.start), asset_id=self.asset.id))


class _ReplaceClip(Command):
    def __init__(self, clip: Clip):
        self.clip = clip

    def validate(self, doc, policy) -> Problems:
        t = doc.tracks[self.clip.track_id]
        return [("error.cmd.track_protected", {"id": t.id})] if t.protected and not policy.allow_protected else []

    def run(self, doc, tx):
        tx.put_clip(self.clip)


class _PutInstrument(Command):
    def __init__(self, inst: Instrument):
        self.inst = inst

    def run(self, doc, tx):
        tx.put_in("instruments", self.inst.id, self.inst)


class _Notes(Command):
    def __init__(self, notes):
        self.notes = notes

    def run(self, doc, tx):
        for n in self.notes:
            tx.put_note(n)


# ---------------------------------------------------------------- 고친 값
def chord_lines(chords) -> str:
    return "\n".join(f"{c.start_s:.2f} {chord_name(ChordPoint(tick=0, root=c.root, quality=c.quality))}" for c in chords)


def parse_chord_lines(text: str) -> tuple[list[tuple[float, ChordPoint]], int | None]:
    """("초 코드" 줄들, 읽지 못한 줄 번호). 시각은 커져야 한다."""
    out: list[tuple[float, ChordPoint]] = []
    for i, ln in enumerate(text.splitlines(), 1):
        if not ln.strip():
            continue
        w = ln.split(None, 1)
        try:
            t = float(w[0])
            c = parse_chord(w[1].strip())
        except (ValueError, IndexError):
            return out, i
        if c is None or not 0 <= t <= 86400 or (out and t <= out[-1][0]):
            return out, i
        out.append((t, c))
    return out, None


@dataclass
class Effective:
    """추정에 고친 값을 덮은 것."""
    bpm: float | None
    downbeat: float
    numerator: int | None
    key: tuple[str, str] | None
    chords: list[tuple[float, ChordPoint]]
    edited: frozenset[str]


def clean_edits(edits: dict[str, str]) -> dict[str, str]:
    """쓸 수 있는 값만 남긴다. 바깥 파일에서 온 값은 무엇이든 들어 있을 수 있다."""
    def num(v, lo, hi):
        x = float(v)
        return lo <= x <= hi                                   # nan이면 거짓이다
    ok = {"bpm": lambda v: num(v, BPM_MIN, BPM_MAX), "downbeat": lambda v: num(v, 0, 86400), "meter": lambda v: num(int(v), 1, 32),
          "key": lambda v: v.split(" ")[0] in TONICS and v.split(" ")[1:] in (["major"], ["minor"]), "chords": lambda v: parse_chord_lines(v)[1] is None}
    out = {}
    for k in EDIT_KEYS:
        try:
            if k in edits and ok[k](edits[k]):
                out[k] = edits[k]
        except ValueError:
            pass
    return out


def effective(r: AnalysisResult, edits: dict[str, str]) -> Effective:
    e = clean_edits(edits)
    beats = r.tempo.beats
    down = beats[min(r.meter.downbeat, len(beats) - 1)] if beats else r.start_s
    chords = [(c.start_s, ChordPoint(tick=0, root=c.root, quality=c.quality)) for c in r.chords]
    if "chords" in e:
        chords = parse_chord_lines(e["chords"])[0]
    k = (r.key.tonic, r.key.mode) if r.key.tonic else None
    if "key" in e:
        k = tuple(e["key"].split(" "))
    return Effective(bpm=float(e["bpm"]) if "bpm" in e else r.tempo.bpm, downbeat=float(e.get("downbeat", down)),
                     numerator=int(e["meter"]) if "meter" in e else r.meter.numerator, key=k, chords=chords, edited=frozenset(e))


# ---------------------------------------------------------------- 적용
@dataclass(frozen=True)
class ApplyOptions:
    tempo: bool = True
    follow: bool = False          # 박마다 다른 간격을 마디별 템포로 옮긴다
    key: bool = True
    chords: bool = True
    melody: bool = True
    only_clear: bool = False      # 분명한 음만
    grid: int = 0                 # 0이면 들린 시각 그대로
    cents: bool = False           # 음의 미세한 높낮이를 남긴다


def find_clip(doc, item: AnalysisItem, start_s: float) -> Clip | None:
    cs = sorted((c for c in doc.clips.values() if item.asset_id and c.asset_id == item.asset_id), key=lambda c: (c.start_tick, c.id))
    tm = TempoMap(list(doc.timing.tempo))
    for c in cs:
        d = tm.tick_to_seconds(c.start_tick + c.length_tick) - tm.tick_to_seconds(c.start_tick)
        if c.source_offset_s <= start_s + 1e-3 < c.source_offset_s + d:
            return c
    return cs[0] if cs else None


def _bar_points(beats: tuple, first: int, num: int) -> list[float]:
    return list(beats[first::num])


def build_apply(doc, item: AnalysisItem, r: AnalysisResult, edits: dict[str, str], o: ApplyOptions, *, track_name: str = "melody",
                instrument_name: str = "GM 1") -> tuple[CompositeCommand | None, Losses]:
    """추정을 프로젝트에 옮기는 명령과 달라지는 것의 목록. 옮길 것이 없으면 명령은 None이다. 원본 음원과 분석 파일은 바꾸지 않는다."""
    ef, L, cmds = effective(r, edits), [], []
    timing, clip = doc.timing, find_clip(doc, item, r.start_s)
    c0 = clip.source_offset_s if clip else r.start_s          # start에 놓이는 원본 시각
    start = clip.start_tick if clip else 0
    old_tm = TempoMap(list(timing.tempo))
    if o.tempo and ef.bpm is not None:
        num = ef.numerator or 4
        if ef.numerator is None:
            L.append(("analysis.loss.meter_unknown", {}))
        elif r.meter.certainty != "clear" and "meter" not in ef.edited:
            L.append(("analysis.loss.meter_unsure", {"n": num}))
        if r.tempo.certainty != "clear" and "bpm" not in ef.edited:
            L.append(("analysis.loss.tempo_unsure", {"bpm": f"{ef.bpm:.2f}"}))
        bpm = min(BPM_MAX, max(BPM_MIN, ef.bpm))
        if bpm != ef.bpm:
            L.append(("analysis.loss.bpm_range", {"bpm": f"{bpm:g}"}))
        bar = num * 960
        bars = _bar_points(r.tempo.beats, r.meter.downbeat, num) if o.follow and not ef.edited & {"bpm", "downbeat", "meter"} else []
        down = bars[0] if bars else ef.downbeat
        rates = [min(BPM_MAX, max(BPM_MIN, 60 * num / (b - a))) for a, b in zip(bars, bars[1:]) if b > a]
        lead = (down - c0) * (rates[0] if rates else bpm) * 16  # 클립 처음부터 첫 마디까지의 tick(960/60)
        k = max(math.ceil(lead / bar - 1e-6), round((start + lead) / bar))
        start = max(0, round(k * bar - lead))
        if rates:
            tempo = [TempoPoint(tick=0, bpm=rates[0])] if k > 0 else []
            tempo += [TempoPoint(tick=(k + i) * bar, bpm=v) for i, v in enumerate(rates)]
        else:
            tempo = [TempoPoint(tick=0, bpm=bpm)]
            if r.tempo.drift > 0 and "bpm" not in ef.edited:
                L.append(("analysis.loss.drift", {"percent": f"{r.tempo.drift * 100:.1f}"}))
        timing = timing.model_copy(update={"tempo": tuple(tempo), "meter": (MeterPoint(tick=0, numerator=num, denominator=4),)})
        others = sum(c.asset_id is not None and (clip is None or c.id != clip.id) for c in doc.clips.values())
        if others:
            L.append(("analysis.loss.other_audio", {"count": others}))
        if doc.notes:
            L.append(("analysis.loss.other_notes", {"count": len(doc.notes)}))
    elif o.tempo:
        L.append(("analysis.loss.no_tempo", {}))
    tm = TempoMap(list(timing.tempo))
    base = tm.tick_to_seconds(start)
    mm = MeterMap(list(timing.meter))

    def place(sec: float) -> int:
        return max(0, tm.seconds_to_tick(max(0.0, base + sec - c0)))
    lo, hi = place(r.start_s), place(r.end_s)
    if o.key and ef.key is not None:
        if r.key.certainty != "clear" and "key" not in ef.edited:
            L.append(("analysis.loss.key_unsure", {}))
        at = mm.bar_start_tick(mm.tick_to_bbt(lo)[0])
        keep = [k for k in timing.key if not at <= k.tick < hi]
        if not any(k.tick == 0 for k in keep) and at > 0:
            keep.insert(0, timing.key[0])
        timing = timing.model_copy(update={"key": tuple(sorted([*keep, KeyPoint(tick=at, tonic=ef.key[0], mode=ef.key[1])], key=lambda k: k.tick))})
    elif o.key:
        L.append(("analysis.loss.no_key", {}))
    if timing != doc.timing:
        cmds.append(SetTiming(timing))
    if clip is not None and timing.tempo != doc.timing.tempo or start != (clip.start_tick if clip else 0):
        if clip is not None:                                  # 템포가 바뀌어도 음원이 들리는 길이는 그대로 둔다
            sec = old_tm.tick_to_seconds(clip.start_tick + clip.length_tick) - old_tm.tick_to_seconds(clip.start_tick)
            cmds.append(_ReplaceClip(clip.model_copy(update={"start_tick": start, "length_tick": max(1, tm.seconds_to_tick(base + sec) - start)})))
    if o.chords and ef.chords:
        pts, moved = {}, 0
        for t, c in ef.chords:
            k = place(t)
            if o.tempo and ef.bpm is not None:
                k = round(k / 960) * 960
            moved += k in pts
            pts[k] = c.model_copy(update={"tick": k})
        old = doc.extensions.composition.chords
        a, tail = min(pts), next((c for c in reversed(old) if c.tick <= hi), None)
        new = [c for c in old if c.tick < a or c.tick > hi] + [c for c in pts.values()]
        if hi not in pts and hi > max(pts):
            new.append(tail.model_copy(update={"tick": hi}) if tail else ChordPoint(tick=hi))
        cmds.append(SetChords(sorted(new, key=lambda c: c.tick)))
        if moved:
            L.append(("analysis.loss.chord_merged", {"count": moved}))
        weak = sum(c.certainty != "clear" for c in r.chords)
        if weak and "chords" not in ef.edited:
            L.append(("analysis.loss.chord_unsure", {"count": weak}))
        L.append(("analysis.loss.voicing", {}))
    elif o.chords:
        L.append(("analysis.loss.no_chords", {}))
    if o.melody:
        cmds += _melody(r, o, place, mm, track_name, instrument_name, L)
    if not cmds:
        return None, L
    return CompositeCommand(cmds, "cmd.apply_analysis"), L


def _melody(r: AnalysisResult, o: ApplyOptions, place, mm: MeterMap, name: str, inst_name: str, L: Losses) -> list[Command]:
    heard = [n for n in r.melody.notes if not (o.only_clear and n.certainty != "clear")]
    if (left := len(r.melody.notes) - len(heard)):
        L.append(("analysis.loss.skipped", {"count": left}))
    if not heard:
        L.append(("analysis.loss.no_melody", {}))
        return []
    spans, far = [], 0
    for n in heard:
        a, b = place(n.start_s), place(n.end_s)
        if o.grid:
            q = round(a / o.grid) * o.grid
            far = max(far, abs(q - a))
            a, b = q, max(q + o.grid, round(b / o.grid) * o.grid)
        spans.append((a, max(a + 1, b), n))
    # 격자에 맞춘 뒤 같은 높이가 겹치면 앞 음을 줄이고, 같은 자리에 온 음은 하나만 남긴다
    spans.sort(key=lambda s: (s[2].pitch, s[0]))
    out, dropped = [], 0
    for a, b, n in spans:
        if out and out[-1][2].pitch == n.pitch and out[-1][1] > a:
            if out[-1][0] == a:
                dropped += 1
                continue
            out[-1] = (out[-1][0], a, out[-1][2])
        out.append((a, b, n))
    s = mm.bar_start_tick(mm.tick_to_bbt(min(a for a, _, _ in out))[0])
    e = max(b for _, b, _ in out)
    bar, *rest = mm.tick_to_bbt(e)
    e = mm.bar_start_tick(bar + (rest != [1, 0]))
    inst = Instrument(id=new_id(), engine="fluidsynth", source_kind="library", source="fluidr3.gm", name=inst_name)
    t = Track(id=new_id(), name=name[:128], instrument_id=inst.id)
    c = Clip(id=new_id(), track_id=t.id, name=name[:128], start_tick=s, length_tick=e - s)
    notes = [Note(id=new_id(), clip_id=c.id, pitch=n.pitch, start_tick=a - s, length_tick=b - a, velocity=n.velocity, tuning_cents=n.cents if o.cents else 0.0)
             for a, b, n in sorted(out, key=lambda x: (x[0], x[2].pitch))]
    for key, k in (("unsure", sum(n.certainty != "clear" for n in heard)), ("bend", sum(n.bend_cents > 60 for n in heard)),
                   ("cents", 0 if o.cents else sum(abs(n.cents) > 10 for n in heard)), ("merged", dropped)):
        if k:
            L.append((f"analysis.loss.{key}", {"count": k}))
    if o.grid and far:
        L.append(("analysis.loss.quantized", {"beats": f"{far / 960:.2f}"}))
    L.append(("analysis.loss.timbre", {}))
    return [_PutInstrument(inst), AddTrack(t), AddClip(c), _Notes(notes)]
