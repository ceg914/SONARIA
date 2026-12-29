"""STEP 9 저장 계층: 곡 목록, 폴더 이동, ID 중복, 공유 자료의 복사와 참조, 버전, 중단된 저장, 구버전."""
from __future__ import annotations

import json
import os
import shutil

import pytest

from sonaria.commands.edits import AddEffect, AddTrack, RemoveEffect, SetEffectParam
from sonaria.commands.express import SetAutomation, lane_of
from sonaria.commands.harmony import DeletePattern, SavePattern
from sonaria.commands.shared import LinkShared, PlaceShared, SyncShared, UnlinkShared
from sonaria.core.errors import StorageError
from sonaria.model.entities import EffectInstance, Pattern, PatternNote, Track
from sonaria.model.shared import chain_of, digest, link_state, live_links, motif_of
from sonaria.storage.session import ProjectSession
from sonaria.storage.workspace import FILE, WorkspaceStore, order_songs


def pattern(pid="p1", pitches=(60, 64, 67), name="주제"):
    return Pattern(id=pid, name=name, length_tick=1920, notes=tuple(PatternNote(pitch=p, start_tick=480 * i, length_tick=400, velocity=90) for i, p in enumerate(pitches)))


def song(parent, name, track=True):
    s = ProjectSession.create(parent, name)
    if track:
        s.history.execute(AddTrack(Track(id="t", name="현")))
        s.save()
    return s


@pytest.fixture
def ws(tmp_path):
    return WorkspaceStore.create(tmp_path / "한글 폴더", "달의 노래 OST")


def code(e):
    return e.value.code


def test_song_list_is_read_without_opening(ws):
    a, b = song(ws.root / "projects", "여는 곡"), song(ws.root / "projects", "싸움", track=False)
    b.history.execute(SavePattern(pattern()))
    b.save_version("첫 판")
    for s in (a, b):
        s.close()
        ws.add(s.root)
    ws.change(b.doc.info.id, status="mixing", tags=["보스", "2막"])
    again = WorkspaceStore.open(ws.root / FILE)
    x, y = again.songs()
    assert (x.name, x.tracks, x.bpm, x.state) == ("여는 곡", 1, 120.0, "ok") and (y.name, y.versions, y.entry.status) == ("싸움", 1, "mixing")
    assert not (a.root / ".lock").exists() and again.ws.projects[0].path == "projects/여는 곡"
    names = lambda **k: [s.name for s in order_songs(again.songs(), **k)]  # noqa: E731
    assert names(text="보스 2막") == ["싸움"] and names(text="보스 여는") == [] and names(status="mixing") == ["싸움"]
    assert names(by="name") == ["싸움", "여는 곡"] and names(by="saved") == ["싸움", "여는 곡"]
    again.move(b.doc.info.id, -1)
    assert names() == ["싸움", "여는 곡"] and [e.name for e in WorkspaceStore.open(ws.root).ws.projects] == ["싸움", "여는 곡"]
    again.remove(a.doc.info.id)
    assert names() == ["싸움"] and a.manifest_file.is_file()


def test_whole_workspace_and_single_song_can_move(ws, tmp_path):
    s = song(ws.root / "projects", "곡 하나")
    s.close()
    out = song(tmp_path / "바깥", "멀리 있는 곡")
    out.close()
    ws.add(s.root)
    ws.add(out.manifest_file)
    new = tmp_path / "옮긴 곳"
    shutil.move(str(ws.root), str(new))
    w = WorkspaceStore.open(new)
    assert [x.state for x in w.songs()] == ["ok", "missing"]      # 안의 곡은 상대 경로라 따라온다
    w.relink(out.doc.info.id, out.root)
    assert [x.state for x in w.songs()] == ["ok", "ok"]
    (new / "projects" / "곡 하나").rename(new / "projects" / "새 이름")
    assert w.songs()[0].state == "missing"
    assert w.find_moved() == [(s.doc.info.id, new / "projects" / "새 이름")]
    with pytest.raises(StorageError) as e:
        w.relink(s.doc.info.id, out.root)
    assert code(e) == "error.workspace.other_project" and w.songs()[0].state == "missing"
    w.relink(*w.find_moved()[0])
    assert w.songs()[0].state == "ok" and w.find_moved() == []


def test_copied_folder_gets_a_new_id_only_when_asked(ws):
    s = song(ws.root / "projects", "원본")
    s.close()
    ws.add(s.root)
    copy = ws.root / "projects" / "원본 사본"
    shutil.copytree(s.root, copy)
    with pytest.raises(StorageError) as e:
        ws.add(copy)
    assert code(e) == "error.workspace.duplicate_id" and len(ws.ws.projects) == 1
    before = {p: p.read_bytes() for p in s.root.rglob("*") if p.is_file()}
    new = ws.renew_id(copy)
    ws.add(copy)
    r = ProjectSession.open(copy).session
    assert r.doc.info.id == new != s.doc.info.id and r.doc.info.copied_from == s.doc.info.id and set(r.doc.tracks) == {"t"}
    r.close()
    assert before == {p: p.read_bytes() for p in s.root.rglob("*") if p.is_file()} and [x.state for x in ws.songs()] == ["ok", "ok"]
    with pytest.raises(StorageError) as e:
        ws.add(copy)
    assert code(e) == "error.workspace.already"


def test_two_songs_share_a_motif_and_one_goes_its_own_way(ws):
    a, b = song(ws.root / "projects", "가"), song(ws.root / "projects", "나")
    for s in (a, b):
        ws.add(s.root)
    a.history.execute(SavePattern(pattern()))
    item = ws.put(motif_of(pattern(), "달의 주제"))
    a.history.execute(LinkShared(item, "p1"))
    b.history.execute(PlaceShared(item, link=True))
    b.history.execute(PlaceShared(item, link=False))
    (lb,) = live_links(b.doc)
    copy = next(p for p in b.doc.extensions.composition.patterns if p.id != lb.local_id)
    for s in (a, b):
        s.save()
    imp = ws.impact(item)
    assert [(i.song.name, i.places, i.stale) for i in imp] == [("가", 1, 0), ("나", 1, 0)]      # 사본은 세지 않는다

    changed = ws.put(motif_of(pattern(pitches=(60, 63, 67)), "달의 주제", id=item.id), expect=digest(item))
    assert [i.stale for i in ws.impact(changed)] == [1, 1]
    got = lambda s, pid: next(p for p in s.doc.extensions.composition.patterns if p.id == pid)  # noqa: E731
    assert got(b, lb.local_id).notes[1].pitch == 64 and link_state(b.doc, lb, changed) == "outdated"     # 받기 전에는 그대로다
    b.history.execute(SyncShared(lb, changed))
    assert got(b, lb.local_id).notes[1].pitch == 63 and got(b, copy.id).notes[1].pitch == 64
    assert link_state(b.doc, live_links(b.doc)[0], changed) == "latest" and got(a, "p1").notes[1].pitch == 64
    b.history.undo()
    assert got(b, lb.local_id).notes[1].pitch == 64 and live_links(b.doc) == [lb]

    a.history.execute(UnlinkShared("motif", "p1"))
    a.save()
    assert live_links(a.doc) == [] and [i.song.name for i in ws.impact(changed)] == ["나"]
    ws.drop(changed)
    b.save()
    b.close()
    r = ProjectSession.open(b.root).session                      # 공유본이 없어도 곡은 온전히 열린다
    assert got(r, lb.local_id).notes[1].pitch == 64 and link_state(r.doc, live_links(r.doc)[0], None) == "missing"
    r.close()


def test_shared_chain_keeps_automation_and_sees_local_edits(ws):
    a = song(ws.root / "projects", "가")
    fx = (EffectInstance(instance_id="e1", type_id="builtin.eq"), EffectInstance(instance_id="d1", type_id="builtin.delay", params={"time_ms": 300.0}))
    for f in fx:
        a.history.execute(AddEffect("t", f))
    a.history.execute(SetAutomation("t", "fx:d1:mix", {0: 0.1, 960: 0.5}))
    item = ws.put(chain_of(a.doc.mix["t"].insert_effects, "먼 울림"))
    a.history.execute(LinkShared(item, "t"))
    link = live_links(a.doc)[0]
    a.history.execute(SetEffectParam("t", "d1", "time_ms", 500.0))
    assert link_state(a.doc, link, item) == "edited" and ws.item("chain", item.id).effects[1].params["time_ms"] == 300.0     # 공유본은 그대로
    new = ws.put(item.model_copy(update={"effects": (item.effects[0], item.effects[1].model_copy(update={"params": {"time_ms": 700.0}}))}), expect=digest(item))
    assert link_state(a.doc, link, new) == "both"
    a.history.execute(SyncShared(link, new))
    e = a.doc.mix["t"].insert_effects
    assert [f.instance_id for f in e] == ["e1", "d1"] and e[1].params["time_ms"] == 700.0 and lane_of(a.doc, "t", "fx:d1:mix") is not None
    a.history.execute(PlaceShared(new, link=True, target="master"))
    assert [f.type_id for f in a.doc.master.insert_effects] == ["builtin.eq", "builtin.delay"] and a.doc.master.insert_effects[0].instance_id != "e1"
    h = a.doc.state_hash()
    a.history.undo(); a.history.redo()
    assert a.doc.state_hash() == h
    a.history.execute(RemoveEffect("t", "e1"))
    assert link_state(a.doc, live_links(a.doc)[0], new) == "edited"


def test_links_of_deleted_places_disappear_and_unused_projects_stay_the_same(ws):
    a = song(ws.root / "projects", "가")
    assert b'"links"' not in a.doc.to_parts()["extensions"]
    item = ws.put(motif_of(pattern()))
    a.history.execute(PlaceShared(item, link=True))
    a.history.execute(DeletePattern(live_links(a.doc)[0].local_id))
    assert live_links(a.doc) == []
    a.history.undo()
    assert len(live_links(a.doc)) == 1


def test_versions_survive_pruning_and_restore_keeps_the_present(tmp_path):
    s = ProjectSession.create(tmp_path, "곡", revisions_keep=2)
    s.history.execute(AddTrack(Track(id="t1", name="첫 트랙")))
    v = s.save_version("초안")
    for k in range(6):
        s.history.execute(AddTrack(Track(id=f"x{k}", name=f"{k}")))
        s.save()
    assert (s.root / "revisions" / v.base_revision).is_dir()
    s.restore_version(v.id, "되돌리기 전")
    assert list(s.doc.tracks) == ["t1"] and s.history.is_modified and [b.name for b in s.doc.extensions.branches] == ["초안", "되돌리기 전"]
    s.save()
    s.restore_version(s.doc.extensions.branches[1].id, "다시")
    assert len(s.doc.tracks) == 7
    copy = s.save_as(tmp_path, "사본")
    assert copy.doc.extensions.branches == ()                     # 버전 파일은 원본에만 있다
    copy.close()
    shutil.rmtree(s.root / "revisions" / v.base_revision)
    before = s.doc.state_hash()
    with pytest.raises(StorageError):
        s.restore_version(v.id, "x")
    assert s.doc.state_hash() == before
    s.close()


@pytest.mark.parametrize("target", ["workspace", "item"])
def test_interrupted_write_keeps_the_old_file(ws, monkeypatch, target):
    item = ws.put(motif_of(pattern()))
    before = {p: p.read_bytes() for p in ws.root.rglob("*") if p.is_file()}
    real = os.replace

    def stop(a, b):
        raise OSError("전원이 꺼진 것처럼 멈춤")

    monkeypatch.setattr(os, "replace", stop)
    with pytest.raises(OSError):
        ws.update(name="새 이름") if target == "workspace" else ws.put(item.model_copy(update={"name": "새"}), expect=digest(item))
    monkeypatch.setattr(os, "replace", real)
    assert before == {p: p.read_bytes() for p in ws.root.rglob("*") if p.is_file()} and ws.ws.name == "달의 노래 OST"
    ws.update(name="새 이름")
    assert WorkspaceStore.open(ws.root).ws.name == "새 이름"


def test_two_windows_do_not_overwrite_each_other(ws):
    other = WorkspaceStore.open(ws.root)
    item = ws.put(motif_of(pattern()))
    ws.update(name="먼저")
    with pytest.raises(StorageError) as e:
        other.update(name="나중")
    assert code(e) == "error.workspace.changed" and other.ws.name == "먼저" and WorkspaceStore.open(ws.root).ws.name == "먼저"
    other.update(name="나중")
    ws.put(motif_of(pattern(pitches=(50,)), id=item.id), expect=digest(item))
    with pytest.raises(StorageError):
        other.put(motif_of(pattern(pitches=(51,)), id=item.id), expect=digest(item))
    assert ws.item("motif", item.id).notes[0].pitch == 50


def test_old_new_and_broken_files(ws, tmp_path):
    f = ws.root / FILE
    old = {"schema_version": 1, "id": "w", "name": "옛 작업 공간", "projects": [{"project_id": "p", "path": "projects/a", "name": "a"}], "motifs": ["motifs/x.json"], "presets": []}
    raw = json.dumps(old, ensure_ascii=False).encode()
    f.write_bytes(raw)
    w = WorkspaceStore.open(ws.root)
    assert w.ws.name == "옛 작업 공간" and w.ws.projects[0].status == "idea" and (ws.root / "workspace.v1.json").read_bytes() == raw and f.read_bytes() == raw
    w.update(name="고침")
    assert json.loads(f.read_bytes())["schema_version"] == 2 and WorkspaceStore.open(ws.root).ws.projects == w.ws.projects
    f.write_text('{"schema_version": 3}')
    with pytest.raises(StorageError) as e:
        WorkspaceStore.open(ws.root)
    assert code(e) == "error.storage.schema_too_new"
    for bad in ("{", "[]", '{"schema_version": 2}', '{"schema_version": null}'):
        f.write_text(bad)
        with pytest.raises(StorageError) as e:
            WorkspaceStore.open(ws.root)
        assert code(e) == "error.workspace.broken"
    with pytest.raises(StorageError):
        WorkspaceStore.open(tmp_path)

    good = ws.put(motif_of(pattern()))
    (ws.root / "motifs" / "망가짐.json").write_text("{")
    shutil.copy(ws.root / "motifs" / f"{good.id}.json", ws.root / "motifs" / "사본.json")
    got = ws.items("motif")
    assert [i.id for i in got.items] == [good.id] and got.broken == ["망가짐.json", "사본.json"]


def test_damaged_song_is_reported_not_hidden(ws):
    s = song(ws.root / "projects", "가")
    s.close()
    ws.add(s.root)
    rev = s.root / "revisions" / s.current_revision / "arrangement.json"
    rev.write_bytes(rev.read_bytes() + b" ")
    assert ws.songs()[0].state == "broken"
    s.manifest_file.write_text("{")
    assert ws.songs()[0].state == "broken"
