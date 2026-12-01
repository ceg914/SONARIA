"""S1-04 데이터 모델, S1-05 편집 명령·실행 취소·검증 계층."""
from __future__ import annotations

import json
import random

import pytest
from .s1util import record

from sonaria.commands.base import CommandHistory, CompositeCommand, EditPolicy, Tx
from sonaria.commands.edits import (AddClip, AddNotes, AddTrack, DeleteClip, DeleteNotes, DeleteTrack, MoveNotes,
                                    MoveTrack, RenameTrack, ResizeNotes, SetExpression, SetTiming)
from sonaria.commands.requests import build_command, parse_request, preview
from sonaria.core.errors import ValidationFailed
from sonaria.model.document import ProjectDocument
from sonaria.model.entities import Clip, Note, NoteExpression, Timing, Track
from sonaria.model.factory import sample_project
from sonaria.model.timebase import MeterPoint, TempoPoint


def _uid(rng):
    import uuid

    return str(uuid.UUID(int=rng.getrandbits(128), version=4))


# ---------------------------------------------------------------- S1-04
def test_s1_04a_json_roundtrip_bytes():
    d = sample_project()
    p1 = d.to_parts()
    d2 = ProjectDocument.from_parts(p1)
    p2 = d2.to_parts()
    same = all(p1[k] == p2[k] for k in p1)
    record("S1-04a", "PASS" if same else "FAIL", {"parts": sorted(p1), "bytes": sum(map(len, p1.values()))})
    assert same


def _mutate(parts: dict, part: str, fn) -> dict:
    out = dict(parts)
    d = json.loads(out[part])
    fn(d)
    out[part] = json.dumps(d).encode()
    return out


def test_s1_04b_invalid_rejected():
    base = sample_project().to_parts()
    comp = json.loads(base["composition"])
    n0 = comp["notes"][0]
    arr = json.loads(base["arrangement"])
    cases = {
        "pitch_128": lambda d: d["notes"][0].update(pitch=128),
        "pitch_neg": lambda d: d["notes"][0].update(pitch=-1),
        "length_zero": lambda d: d["notes"][0].update(length_tick=0),
        "start_negative": lambda d: d["notes"][0].update(start_tick=-1),
        "clip_missing": lambda d: d["notes"][0].update(clip_id="no-such-clip"),
        "dup_note_id": lambda d: d["notes"].append(dict(d["notes"][0])),
        "unknown_field": lambda d: d["notes"][0].update(color="#FFFFFF"),
        "nan_velocity": lambda d: d["notes"][0].update(tuning_cents=float("nan")),
        "bad_id_path": lambda d: d["notes"][0].update(id="../escape"),
        "outside_clip": lambda d: d["notes"][0].update(start_tick=10**8),
    }
    results = {}
    for name, fn in cases.items():
        try:
            ProjectDocument.from_parts(_mutate(base, "composition", fn))
            results[name] = False
        except (ValidationFailed, ValueError):
            results[name] = True
    other = {
        "track_ref_missing": ("arrangement", lambda d: d["clips"][0].update(track_id="nope")),
        "track_order_mismatch": ("arrangement", lambda d: d["track_order"].pop()),
        "dup_track_id": ("arrangement", lambda d: d["tracks"].append(dict(d["tracks"][0]))),
        "expr_note_missing": ("performance", lambda d: d["expressions"].append({"note_id": "ghost-note"})),
        "expr_negative_pos": ("performance", lambda d: d["expressions"][0].update(timing_offset_ms=-500.0)),
        "tempo_first_not_zero": ("timing", lambda d: d["timing"]["tempo"][0].update(tick=5)),
        "meter_not_on_bar": ("timing", lambda d: d["timing"]["meter"][1].update(tick=960 * 4 * 12 + 960)),
        "part_header": ("mix", lambda d: d.update(part="master")),
        "schema_version": ("info", lambda d: d.update(schema_version=99)),
        "inf_gain": ("mix", lambda d: d["strips"][0].update(gain_db=float("inf"))),
    }
    # 표현이 음수 위치를 만드는 경우: 첫 음표(tick 0)에 -500 ms
    for name, (part, fn) in other.items():
        try:
            parts = _mutate(base, part, fn) if part != "performance" or name != "expr_negative_pos" else _neg_expr(base)
            ProjectDocument.from_parts(parts)
            results[name] = False
        except (ValidationFailed, ValueError):
            results[name] = True
    ok = all(results.values())
    record("S1-04b", "PASS" if ok else "FAIL", {"cases": results, "count": len(results)})
    assert ok, results


def _neg_expr(base):
    d = ProjectDocument.from_parts(base)
    first = min(d.notes.values(), key=lambda n: d.absolute_tick(n))
    perf = json.loads(base["performance"])
    perf["expressions"] = [{"note_id": first.id, "timing_offset_ms": -500.0}]
    out = dict(base)
    out["performance"] = json.dumps(perf).encode()
    return out


def test_s1_04c_expression_separate_from_composition():
    d = sample_project()
    h = CommandHistory(d)
    comp_before = d.to_parts()["composition"]
    perf_before = d.to_parts()["performance"]
    nid = sorted(d.notes)[3]
    h.execute(SetExpression(nid, NoteExpression(note_id=nid, timing_offset_ms=12.0, velocity=50, articulation="legato")))
    after = d.to_parts()
    ok = after["composition"] == comp_before and after["performance"] != perf_before
    record("S1-04c", "PASS" if ok else "FAIL", {"composition_unchanged": after["composition"] == comp_before,
                                                "performance_changed": after["performance"] != perf_before})
    assert ok


# ---------------------------------------------------------------- S1-05
def _one_of_each(d: ProjectDocument, rng):
    harp, flute, piano = d.track_order
    clip = d.clips_in_track(harp)[0]
    notes = sorted(d.notes_in_clip(clip.id), key=lambda n: n.id)
    new_t = Track(id=_uid(rng), name="새 트랙")
    new_c = Clip(id=_uid(rng), track_id=new_t.id, start_tick=0, length_tick=3840)
    nid = _uid(rng)
    return {
        "AddNotes": AddNotes([Note(id=nid, clip_id=clip.id, pitch=60, start_tick=0, length_tick=240, velocity=90)]),
        "DeleteNotes": DeleteNotes([notes[0].id, notes[1].id]),
        "MoveNotes": MoveNotes([notes[2].id, notes[3].id], 240, -2),
        "ResizeNotes": ResizeNotes([notes[4].id], length_tick=120),
        "SetExpression": SetExpression(notes[5].id, NoteExpression(note_id=notes[5].id, timing_offset_ms=5.0)),
        "AddTrack": AddTrack(new_t, 1),
        "DeleteTrack": DeleteTrack(piano),
        "MoveTrack": MoveTrack(harp, 2),
        "RenameTrack": RenameTrack(flute, "플루트 2"),
        "AddClip": AddClip(Clip(id=_uid(rng), track_id=flute, start_tick=3840 * 8, length_tick=3840)),
        "DeleteClip": DeleteClip(clip.id),
        "SetTiming": SetTiming(d.timing.model_copy(update={"tempo": (TempoPoint(tick=0, bpm=101.5),)})),
        "Composite": CompositeCommand([AddTrack(new_t), AddClip(new_c)]),
    }


def test_s1_05a_each_command_undo_redo():
    rng = random.Random(1)
    res = {}
    for name in _one_of_each(sample_project(), random.Random(1)):
        d = sample_project()
        cmds = _one_of_each(d, random.Random(1))
        h = CommandHistory(d)
        before = d.state_hash()
        h.execute(cmds[name])
        after = d.state_hash()
        h.undo()
        u = d.state_hash()
        h.redo()
        r = d.state_hash()
        res[name] = {"changed": after != before, "undo_equal": u == before, "redo_equal": r == after}
    ok = all(v["changed"] and v["undo_equal"] and v["redo_equal"] for v in res.values())
    record("S1-05a", "PASS" if ok else "FAIL", {"commands": res})
    assert ok, res


def _random_command(d: ProjectDocument, rng: random.Random):
    k = rng.random()
    clips = list(d.clips.values())
    if k < 0.25 and clips:
        c = rng.choice(clips)
        return AddNotes([Note(id=_uid(rng), clip_id=c.id, pitch=rng.randint(30, 100), start_tick=rng.randrange(0, c.length_tick),
                              length_tick=rng.choice([120, 240, 480, 960]), velocity=rng.randint(1, 127))])
    ids = sorted(n.id for n in d.notes.values() if not n.protected)
    if k < 0.45 and ids:
        return MoveNotes(rng.sample(ids, min(len(ids), rng.randint(1, 4))), rng.choice([-240, 0, 240, 480]), rng.randint(-3, 3))
    if k < 0.6 and ids:
        return ResizeNotes(rng.sample(ids, 1), delta_tick=rng.choice([-120, 120, 240]))
    if k < 0.72 and ids:
        return DeleteNotes(rng.sample(ids, min(len(ids), rng.randint(1, 3))))
    if k < 0.8 and ids:
        nid = rng.choice(ids)
        return SetExpression(nid, NoteExpression(note_id=nid, timing_offset_ms=rng.uniform(0, 20), length_scale=rng.uniform(0.5, 1.5)))
    if k < 0.87:
        t = Track(id=_uid(rng), name=f"T{rng.randint(1, 99)}")
        c = Clip(id=_uid(rng), track_id=t.id, start_tick=0, length_tick=3840 * 4)
        return CompositeCommand([AddTrack(t, rng.randint(0, len(d.track_order))), AddClip(c)])
    if k < 0.93 and len(d.track_order) > 1:
        return MoveTrack(rng.choice(d.track_order), rng.randrange(len(d.track_order)))
    if k < 0.97 and len(d.track_order) > 2:
        cands = [t for t in d.track_order if not any(d.notes[i].protected for c in d.clips_by_track.get(t, ())
                                                    for i in d.notes_by_clip.get(c, ()))]
        if cands:
            return DeleteTrack(rng.choice(cands))
    return SetTiming(d.timing.model_copy(update={"tempo": (TempoPoint(tick=0, bpm=round(rng.uniform(60, 180), 2)),)}))


def test_s1_05b_random_1000_undo_redo():
    rng = random.Random(20261201)
    d = sample_project()
    h = CommandHistory(d, limit=1000)
    start = d.state_hash()
    applied, rejected = 0, 0
    while applied < 1000:
        try:
            h.execute(_random_command(d, rng))
            applied += 1
        except ValidationFailed:
            rejected += 1
    end = d.state_hash()
    for _ in range(1000):
        h.undo()
    back = d.state_hash()
    for _ in range(1000):
        h.redo()
    fwd = d.state_hash()
    ok = back == start and fwd == end and not h.can_undo() is False
    record("S1-05b", "PASS" if (back == start and fwd == end) else "FAIL",
           {"applied": applied, "rejected_by_validation": rejected, "undo_to_start": back == start, "redo_to_end": fwd == end})
    assert back == start and fwd == end


def test_s1_05c_invalid_commands_leave_state():
    d = sample_project()
    h = CommandHistory(d)
    h.execute(MoveNotes([sorted(d.notes)[0]], 0, 1))  # 실행 취소 스택에 하나 둔다
    before, depth = d.state_hash(), len(h.undo_stack)
    protected = next(n.id for n in d.notes.values() if n.protected)
    some = sorted(i for i, n in d.notes.items() if not n.protected)[0]
    clip = d.clips[d.notes[some].clip_id]
    bad = {
        "pitch_over": MoveNotes([some], 0, 200),
        "negative": MoveNotes([some], -10**7, 0),
        "outside_clip": MoveNotes([some], clip.length_tick, 0),
        "protected_note": DeleteNotes([protected]),
        "missing_note": DeleteNotes(["no-such"]),
        "length_zero": ResizeNotes([some], length_tick=0) if False else ResizeNotes([some], delta_tick=-10**6),
        "dup_id": AddNotes([d.notes[some]]),
        "missing_clip": AddNotes([Note(id="new-x", clip_id="nope", pitch=60, start_tick=0, length_tick=10, velocity=1)]),
        "missing_track": DeleteTrack("nope"),
        "move_track_range": MoveTrack(d.track_order[0], 99),
        "meter_not_on_bar": SetTiming(d.timing.model_copy(update={"meter": (MeterPoint(tick=0, numerator=4, denominator=4),
                                                                            MeterPoint(tick=100, numerator=3, denominator=4))})),
        "composite_second_bad": CompositeCommand([MoveNotes([some], 240, 0), DeleteNotes(["nope"])]),
    }
    res = {}
    for name, cmd in bad.items():
        try:
            h.execute(cmd)
            res[name] = "applied"
        except ValidationFailed:
            res[name] = "rejected" if (d.state_hash() == before and len(h.undo_stack) == depth) else "rejected_but_changed"
    ok = all(v == "rejected" for v in res.values())
    record("S1-05c", "PASS" if ok else "FAIL", {"cases": res})
    assert ok, res


class _Boom(Exception):
    pass


class _FailingCommand(MoveNotes):
    """적용 도중(문서 일부를 바꾼 뒤) 예외를 일으킨다."""

    def run(self, doc, tx: Tx):
        tx.put_note(self._moved(doc.notes[self.note_ids[0]]))
        raise _Boom()


def test_s1_05d_composite_failure_rolls_back():
    res = {}
    for k in range(6):
        d = sample_project()
        h = CommandHistory(d)
        before = d.state_hash()
        ids = sorted(i for i, n in d.notes.items() if not n.protected)
        children = [MoveNotes([ids[i]], 240, 1) for i in range(6)]
        children[k] = _FailingCommand([ids[k]], 480, 2)
        try:
            h.execute(CompositeCommand(children))
            res[k] = "no_exception"
        except _Boom:
            res[k] = "rolled_back" if d.state_hash() == before and not h.can_undo() else "changed"
    ok = all(v == "rolled_back" for v in res.values())
    record("S1-05d", "PASS" if ok else "FAIL", {"positions": res})
    assert ok


def test_s1_05e_change_log():
    d = sample_project()
    h = CommandHistory(d)
    ids = sorted(i for i, n in d.notes.items() if not n.protected)
    h.execute(MoveNotes(ids[:2], 240, 0))
    h.execute(DeleteNotes(ids[2:3]))
    h.undo()
    h.redo()
    h.undo()
    h.undo()
    seq = [(e.action, e.label_key) for e in h.entries]
    expect = [("do", "cmd.move_notes"), ("do", "cmd.delete_notes"), ("undo", "cmd.delete_notes"), ("redo", "cmd.delete_notes"),
              ("undo", "cmd.delete_notes"), ("undo", "cmd.move_notes")]
    ok = seq == expect and [e.seq for e in h.entries] == list(range(1, 7))
    record("S1-05e", "PASS" if ok else "FAIL", {"entries": seq})
    assert ok


def test_s1_05f_request_layer():
    d = sample_project()
    initial_parts = d.to_parts()  # 직접 명령 비교용으로 같은 시작 문서를 복사(생성 시각까지 같게)
    some = sorted(i for i, n in d.notes.items() if not n.protected)
    clip_id = d.notes[some[0]].clip_id
    bad = {
        "unknown_op": {"operations": [{"op": "run_shell", "cmd": "rm"}]},
        "extra_field": {"operations": [{"op": "delete_note", "note_id": some[0], "force": True}]},
        "pitch_range": {"operations": [{"op": "add_note", "clip_id": clip_id, "pitch": 200, "start_tick": 0, "length_tick": 10}]},
        "empty_ops": {"operations": []},
        "bad_id": {"operations": [{"op": "delete_note", "note_id": "../x"}]},
        "nan": {"operations": [{"op": "set_expression", "note_id": some[0], "timing_offset_ms": float("nan")}]},
        "too_many": {"operations": [{"op": "delete_note", "note_id": some[0]}] * 10001},
    }
    res = {}
    for name, req in bad.items():
        try:
            parse_request(req)
            res[name] = False
        except ValidationFailed:
            res[name] = True
    # 문서 기준 거부(형식은 맞지만 참조·보호 위반)와 오래된 요청
    protected = next(i for i, n in d.notes.items() if n.protected)
    doc_bad = {
        "protected": {"source": "ai", "operations": [{"op": "delete_note", "note_id": protected}]},
        "missing_ref": {"operations": [{"op": "move_note", "note_id": "ghost", "delta_tick": 10}]},
        "stale": {"base_version": d.version + 5, "operations": [{"op": "delete_note", "note_id": some[0]}]},
    }
    h = CommandHistory(d)
    before = d.state_hash()
    for name, req in doc_bad.items():
        try:
            cmd = build_command(d, parse_request(req))
            h.execute(cmd, EditPolicy(source="ai"))
            res[name] = False
        except ValidationFailed:
            res[name] = d.state_hash() == before
    # 정상 요청 = 직접 만든 명령과 같은 결과
    req = {"base_version": d.version, "operations": [{"op": "move_note", "note_id": some[1], "delta_tick": 240, "delta_pitch": 2},
                                                     {"op": "resize_note", "note_id": some[2], "length_tick": 120},
                                                     {"op": "delete_note", "note_id": some[3]}]}
    cmd = build_command(d, parse_request(json.dumps(req)))
    assert preview(d, cmd, EditPolicy()) == [] and d.state_hash() == before
    h.execute(cmd)
    via_request = d.state_hash()
    d2 = ProjectDocument.from_parts(initial_parts)
    h2 = CommandHistory(d2)
    h2.execute(CompositeCommand([MoveNotes([some[1]], 240, 2), ResizeNotes([some[2]], length_tick=120), DeleteNotes([some[3]])]))
    res["equivalent_result"] = via_request == d2.state_hash()
    ok = all(res.values())
    record("S1-05f", "PASS" if ok else "FAIL", {"cases": res})
    assert ok, res
