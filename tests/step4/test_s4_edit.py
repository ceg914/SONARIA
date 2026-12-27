"""STEP 4 클립·음표 편집 명령과 화면 연결."""
from __future__ import annotations

import random

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from sonaria.commands.arrange import (DuplicateClips, DuplicateNotes, JoinClips, MoveClips, QuantizeNotes, ResizeClip, SetVelocity, SplitClip,
                                      quantize_target)
from sonaria.commands.base import CommandHistory
from sonaria.commands.edits import AddClip, AddNotes, AddTrack, SetExpression
from sonaria.core.errors import SonariaError
from sonaria.model.document import new_document
from sonaria.model.entities import ChannelStrip, Clip, MeterPoint, Note, NoteExpression, TempoPoint, Timing, Track, new_id
from tests.step3.test_s3_library import _wait

pytestmark = pytest.mark.usefixtures("qapp")


def _doc(notes=(), start=3840, length=3840 * 4, meter=(MeterPoint(tick=0, numerator=4, denominator=4),)):
    doc = new_document("t")
    doc.set_timing(Timing(tempo=(TempoPoint(tick=0, bpm=100), TempoPoint(tick=7680, bpm=140)), meter=tuple(meter)))
    h = CommandHistory(doc)
    t = Track(id=new_id(), name="a")
    h.execute(AddTrack(t, strip=ChannelStrip(track_id=t.id)))
    c = Clip(id=new_id(), track_id=t.id, start_tick=start, length_tick=length)
    h.execute(AddClip(c))
    ns = [Note(id=new_id(), clip_id=c.id, pitch=p, start_tick=s, length_tick=ln, velocity=v) for p, s, ln, v in notes]
    if ns:
        h.execute(AddNotes(ns))
    return doc, h, c.id, [n.id for n in ns]


def _heard(doc):
    """소리가 되는 음: 클립 끝에서 자른 절대 (시작, 끝, 음높이, 세기)."""
    from sonaria.audio.compile import clip_spans

    return sorted(s for c in doc.clips.values() for s in clip_spans(doc, c, doc.tempo_map, sorted(doc.notes_by_clip.get(c.id, ()))) if s)


def _code(fn):
    with pytest.raises(SonariaError) as e:
        fn()
    assert e.value.messages()[0] != e.value.code
    return e.value.code


def test_split_join_keep_sound():
    doc, h, c, ids = _doc([(60, 0, 960, 90), (60, 0, 960, 91), (64, 3840, 960, 90), (67, 3000, 2000, 80), (70, 3839, 1, 80)])
    h.execute(SetExpression(ids[2], NoteExpression(note_id=ids[2], velocity=50)))
    heard, state = _heard(doc), doc.state_hash()
    cmd = SplitClip(c, 3840 * 2)
    assert cmd.crossing(doc) == 1
    h.execute(cmd)
    r = cmd.right_id
    assert doc.notes[ids[2]].clip_id == r and doc.notes[ids[2]].start_tick == 0 and doc.notes[ids[4]].clip_id == c   # 경계의 음은 뒤 클립
    assert len(_heard(doc)) == 5 and [a for a, b in zip(_heard(doc), heard) if a != b] == [(6840, 7680, 67, 80)]     # 걸친 음만 짧아진다
    h.execute(JoinClips([r, c]))
    assert _heard(doc) == heard and list(doc.clips) == [c] and doc.state_hash() == state
    h.undo(); h.undo()
    assert doc.state_hash() == state
    for at in (3840, 3840 * 5, 0):
        assert _code(lambda: h.execute(SplitClip(c, at))) == "error.cmd.split_outside"
    assert _code(lambda: h.execute(JoinClips([c]))) == "error.cmd.join_clips"


def test_move_resize_duplicate():
    doc, h, c, ids = _doc([(60, 0, 960, 90), (62, 9600, 960, 90)])
    h.execute(SetExpression(ids[0], NoteExpression(note_id=ids[0], velocity=33)))
    b = Track(id=new_id(), name="b")
    h.execute(AddTrack(b, strip=ChannelStrip(track_id=b.id)))
    state = doc.state_hash()
    h.execute(MoveClips([c], -960, b.id))
    assert doc.clips[c].start_tick == 2880 and [x.id for x in doc.clips_in_track(b.id)] == [c] and _heard(doc)[0][0] == 2880
    assert _code(lambda: h.execute(MoveClips([c], -3000))) == "error.cmd.clip_negative"
    assert _code(lambda: h.execute(ResizeClip(c, 9600))) == "error.cmd.clip_cuts_notes" and _code(lambda: h.execute(ResizeClip(c, 0))) == "error.cmd.clip_length"
    h.execute(ResizeClip(c, 9601))
    dup = DuplicateClips([c], 9601)
    h.execute(dup)
    n = [x for x in doc.notes_in_clip(dup.ids[c])]
    assert len(n) == 2 and not {x.id for x in n} & set(ids) and doc.expressions[dup.ids[ids[0]]].velocity == 33
    after = doc.state_hash()
    for _ in range(3):
        h.undo()
    assert doc.state_hash() == state
    for _ in range(3):
        h.redo()
    assert doc.state_hash() == after                                  # 다시 실행해도 같은 ID
    k = DuplicateNotes(ids[:1], 480, 12)
    h.execute(k)
    x = doc.notes[k.ids[ids[0]]]
    assert (x.start_tick, x.pitch, doc.expressions[x.id].note_id) == (480, 72, x.id)
    h.execute(SetVelocity(ids, delta=100))
    assert {doc.notes[i].velocity for i in ids} == {127}


def test_protected_content_is_not_moved():
    doc, h, c, ids = _doc([(60, 0, 960, 90)])
    doc.put_note(doc.notes[ids[0]].model_copy(update={"protected": True}))
    state = doc.state_hash()
    for cmd in (MoveClips([c], 960), SplitClip(c, 5000), QuantizeNotes(ids, 240), SetVelocity(ids, value=1)):
        assert _code(lambda: h.execute(cmd)) == "error.cmd.note_protected"
    assert doc.state_hash() == state
    d = DuplicateNotes(ids, 960)
    h.execute(d)
    assert not doc.notes[d.ids[ids[0]]].protected                     # 사본은 고칠 수 있다


def test_quantize():
    assert [quantize_target(t, 240, 0) for t in (0, 119, 120, 121, 240, 359, 361)] == [0, 0, 0, 240, 240, 240, 480]
    assert [quantize_target(t, 240, 1) for t in (240, 320, 330, 470)] == [320, 320, 320, 480]
    assert all(quantize_target(quantize_target(t, 240, s), 240, s) == quantize_target(t, 240, s) for t in range(0, 2000, 7) for s in (0, .33, .5, 1))
    # 3/4 다음 7/8: 격자는 마디마다 새로 센다(7/8 마디는 3360 tick이라 1/4 격자로 나누어떨어지지 않는다)
    doc, h, c, ids = _doc([(60, 2880 + 1000, 500, 90), (61, 2880 + 3350, 500, 90), (62, 20, 470, 90)], start=0,
                          meter=(MeterPoint(tick=0, numerator=3, denominator=4), MeterPoint(tick=2880, numerator=7, denominator=8)))
    state = doc.state_hash()
    h.execute(QuantizeNotes(ids, 960))
    assert [doc.notes[i].start_tick for i in ids] == [2880 + 960, 2880 + 3360, 0]
    h.undo()
    assert doc.state_hash() == state
    h.execute(QuantizeNotes(ids[2:], 240, strength=0.5, ends=True))
    assert (doc.notes[ids[2]].start_tick, doc.notes[ids[2]].length_tick) == (10, 475)
    # 격자가 클립 밖으로 나가면 그대로 둔다
    doc, h, c, ids = _doc([(60, 3700, 100, 90)], start=0, length=3800)
    h.execute(QuantizeNotes(ids, 960))
    assert doc.notes[ids[0]].start_tick == 3700
    assert _code(lambda: h.execute(QuantizeNotes(ids, 0))) == "error.cmd.quantize"


def test_random_edits_undo_to_the_same_bytes():
    rnd = random.Random(7)
    doc, h, c, ids = _doc([(rnd.randrange(128), rnd.randrange(3840 * 4), rnd.randrange(1, 4000), 80) for _ in range(120)])
    seen = [doc.state_hash()]
    done = 0
    while done < 200:
        cid = rnd.choice(sorted(doc.clips)); cl = doc.clips[cid]
        ns = rnd.sample(sorted(doc.notes), min(5, len(doc.notes)))
        cmd = rnd.choice([lambda: MoveClips([cid], rnd.randrange(-2000, 2000)), lambda: SplitClip(cid, cl.start_tick + rnd.randrange(1, cl.length_tick + 1)),
                          lambda: JoinClips(rnd.sample(sorted(doc.clips), min(2, len(doc.clips)))), lambda: QuantizeNotes(ns, 240, rnd.random(), rnd.random(), True),
                          lambda: DuplicateNotes(ns, 240), lambda: SetVelocity(ns, delta=rnd.randrange(-30, 30)),
                          lambda: ResizeClip(cid, cl.length_tick + rnd.randrange(-500, 500)), lambda: DuplicateClips([cid], 960)])()
        try:
            h.execute(cmd)
        except SonariaError:
            assert doc.state_hash() == seen[-1]                       # 거절한 명령은 아무것도 바꾸지 않는다
            continue
        done += 1
        if len(doc.notes) > 3000:
            break
        seen.append(doc.state_hash())
        assert all(0 <= n.start_tick < doc.clips[n.clip_id].length_tick for n in doc.notes.values())
    last = doc.state_hash()
    for s in reversed(seen[:-1] if done == len(seen) - 1 else seen):
        h.undo()
        assert doc.state_hash() == s
    while h.can_redo():
        h.redo()
    assert doc.state_hash() == last


def test_ui_edit_save_reopen(qapp, make_window, tmp_path, native, monkeypatch):
    """화면에서 범위 선택, 복제, 퀀타이즈, 클립 끌기·나누기·합치기 뒤 저장하고 다시 연다. 재생 계획은 새로 만든 것과 같다."""
    from sonaria.audio.compile import plan_tracks
    from sonaria.ui import editor_ui

    ctx, win = make_window(start_engine=False)
    win.create_project(tmp_path / "프로젝트", "편집")
    win.add_track()
    doc, roll, tl = win.session.doc, win.piano.canvas, win.timeline.canvas
    cid = win.sel_clip
    for p, s in ((60, 0), (64, 250), (67, 960)):
        roll.edit_requested.emit("add", (p, s, 240))
    roll.resize(roll.sizeHint())
    a, b = QPoint(roll._x(1300), roll._y(68) - 2), QPoint(roll._x(0), roll._y(59) + 4)
    QTest.mousePress(roll, Qt.LeftButton, pos=a); QTest.mouseMove(roll, b); QTest.mouseRelease(roll, Qt.LeftButton, pos=b)
    assert len(roll.selected) == 3 and len(win.sel_notes) == 3
    win.editor.duplicate()
    assert len(doc.notes) == 6 and sorted(doc.notes[i].start_tick for i in win.sel_notes) == [1200, 1450, 2160]
    monkeypatch.setattr(editor_ui.QuantizeDialog, "exec", lambda self: editor_ui.QDialog.Accepted)
    win.actions_["edit.quantize"].trigger()
    assert sorted(doc.notes[i].start_tick for i in win.sel_notes) == [1200, 1440, 2160]
    QTest.keyClick(roll, Qt.Key_Down, Qt.ControlModifier)
    assert {doc.notes[i].velocity for i in win.sel_notes} == {91}

    win.piano.canvas.selected.clear(); win._on_notes_selected([])
    assert win.editor.split_at(1000) and len(doc.clips) == 2 and "1" in win.statusBar().currentMessage()   # 67번 음이 걸친다
    left, right = (c.id for c in doc.clips_in_track(win.sel_track))
    tl.resize(tl.sizeHint())
    y = 22 + 8 + tl.sizeHint().height() // 4
    y = next(y for y in range(tl.height()) if tl._hit(QPoint(tl._x(3000), y))[1] == right)
    p = QPoint(tl._x(3000), y)
    q = p + QPoint(tl._x(3840) - tl._x(0), 0)
    QTest.mousePress(tl, Qt.LeftButton, pos=p); QTest.mouseRelease(tl, Qt.LeftButton, pos=q)
    assert doc.clips[right].start_tick == 1000 + 3840 and win.sel_clip == right
    win.undo()
    QTest.mouseClick(tl, Qt.LeftButton, Qt.ShiftModifier, QPoint(tl._x(500), y))
    assert tl.selection() == [left, right]
    win.actions_["edit.join"].trigger()
    assert list(doc.clips) == [left] == [cid] and len(doc.notes) == 6
    win.actions_["edit.duplicate"].trigger()
    assert len(doc.clips) == 2 and len(doc.notes) == 12
    tl.grab(); roll.grab()
    win.save()
    assert _wait(qapp, lambda: not win._saving)
    state, root, heard = doc.state_hash(), win.session.root, _heard(doc)
    win.open_project(str(root))
    assert _wait(qapp, lambda: win.session is not None and not win._loading)
    assert win.session.doc.state_hash() == state and _heard(win.session.doc) == heard
    assert plan_tracks(win.session.doc, root).tracks
