"""STEP 9 화면: 작업 공간 창을 눌러 곡 목록, 공유 자료, 버전, 세계관이 파일과 문서에 닿는지 본다."""
from __future__ import annotations

import re
import shutil
import time

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog, QInputDialog, QLabel, QMessageBox, QPushButton

from sonaria.commands.edits import AddEffect, AddTrack, SetEffectParam
from sonaria.commands.harmony import SavePattern
from sonaria.model.entities import EffectInstance, Track
from sonaria.model.shared import live_links
from sonaria.storage.workspace import WorkspaceStore

from .test_s9_workspace import pattern


def wait(qapp, ok, seconds=20.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        qapp.processEvents()
        if ok():
            return True
        time.sleep(0.01)
    return False


class Desk:
    def __init__(self, w, qapp, monkeypatch, tmp):
        self.w, self.qapp, self.tmp = w, qapp, tmp
        self.texts, self.dirs, self.picks, self.asked, self.yes = [], [], [], [], True
        monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: (self.texts.pop(0), True))
        monkeypatch.setattr(QInputDialog, "getItem", lambda _p, _t, _l, items, *a: (items[self.picks.pop(0)], True))
        monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: str(self.dirs.pop(0)))
        monkeypatch.setattr(QMessageBox, "question", lambda _p, _t, text, *a: self.asked.append(text) or (QMessageBox.Yes if self.yes else QMessageBox.No))
        monkeypatch.setattr(QMessageBox, "information", lambda *a: None)
        self.c = w.workspace
        self.d = self.c.show()

    def press(self, name):
        b = self.d.buttons[name]
        assert b.isEnabled(), name
        QTest.mouseClick(b, Qt.LeftButton)
        self.settle()

    def settle(self):
        assert wait(self.qapp, lambda: self.w.ctx.tasks.manager.active_count() == 0 and not self.c.loading and not self.c._timer.isActive())
        self.qapp.processEvents()

    def rows(self, t):
        return [[t.item(r, c).text() for c in range(t.columnCount())] for r in range(t.rowCount())]

    def kind(self, k):
        self.d.kind.setCurrentIndex(self.d.kind.findData(k))


@pytest.fixture
def desk(make_window, qapp, monkeypatch, tmp_path):
    _, w = make_window(start_engine=False)
    w.show()
    return Desk(w, qapp, monkeypatch, tmp_path)


def test_from_empty_to_shared_motif_in_two_songs(desk):
    d, w = desk.d, desk.w
    assert not d.buttons["new_song"].isEnabled() and d.buttons["create"].isEnabled()
    desk.texts, desk.dirs = ["밤의 성 OST"], [desk.tmp]
    desk.press("create")
    root = desk.tmp / "밤의 성 OST"
    for n in ("첫 곡", "둘째 곡"):
        desk.texts = [n]
        desk.press("new_song")
        assert w.session.root == root / "projects" / n
        w.run_command(AddTrack(Track(id="t", name="현")))
        w.session.save()
    assert [r[0] for r in desk.rows(d.table)] == ["첫 곡", "둘째 곡"]

    d.tabs.setCurrentIndex(1)
    w.run_command(SavePattern(pattern()))
    desk.settle()
    desk.texts = ["성의 주제"]
    desk.press("publish")
    w.session.save()
    desk.press("refresh")
    assert desk.rows(d.shared) == [["성의 주제", "", "1"]] and "둘째 곡" in d.impact.text() and desk.rows(d.links)[0][2] == "같음"

    d.tabs.setCurrentIndex(0)
    d.table.selectRow(0)
    desk.press("open_song")
    assert wait(desk.qapp, lambda: w.session is not None and w.session.doc.info.name == "첫 곡")
    desk.settle()
    d.tabs.setCurrentIndex(1)
    desk.press("place_copy")
    assert desk.rows(d.links) == [] and len(w.session.doc.extensions.composition.patterns) == 1
    desk.press("place_link")
    assert len(live_links(w.session.doc)) == 1 and len(w.session.doc.extensions.composition.patterns) == 2
    w.undo()
    desk.settle()
    assert desk.rows(d.links) == []

    desk.texts, desk.picks = ["성의 주제(전투)"], [1, 1]
    desk.press("publish")
    d.shared.selectRow(1)
    desk.press("relate")
    assert desk.rows(d.shared)[1][1] == "성의 주제의 변주: 전투"
    d.shared.selectRow(0)
    desk.press("relate")                    # 변주의 변주로 고리를 만들 수 없다
    assert "없습니다" in d.status.text() and desk.rows(d.shared)[0][1] == ""


def test_pushing_a_chain_shows_who_is_affected(desk):
    d, w, c = desk.d, desk.w, desk.c
    c.create(desk.tmp, "공간")
    for n in ("가", "나"):
        w.create_project(desk.tmp, n)
        w.run_command(AddTrack(Track(id="t", name="기타")))
        w.run_command(AddEffect("t", EffectInstance(instance_id="d", type_id="builtin.delay", params={"time_ms": 300.0})))
        w.session.save()
        desk.press("add_current")
    d.tabs.setCurrentIndex(1)
    desk.kind("chain")
    d.source.setCurrentIndex(d.source.findData("t"))
    desk.texts = ["메아리"]
    desk.press("publish")
    w.session.save()
    w.run_command(SetEffectParam("t", "d", "time_ms", 500.0))
    desk.settle()
    assert desk.rows(d.links)[0] == ["메아리", "기타", "이 곡에서 고침"]
    desk.press("refresh")
    desk.yes = False
    desk.press("push")
    assert "나(1곳" in desk.asked[-1] and list(c.items.values())[0].effects[0].params["time_ms"] == 300.0
    desk.yes = True
    desk.press("push")
    assert list(c.items.values())[0].effects[0].params["time_ms"] == 500.0 and desk.rows(d.links)[0][2] == "같음"
    assert "받지 않은 곳 1" in d.impact.text()          # 저장된 파일은 아직 이전 내용을 가리킨다
    w.run_command(SetEffectParam("t", "d", "time_ms", 900.0))
    desk.settle()
    desk.yes = False
    desk.press("pull")
    assert w.session.doc.mix["t"].insert_effects[0].params["time_ms"] == 900.0
    desk.yes = True
    desk.press("pull")
    assert w.session.doc.mix["t"].insert_effects[0].params["time_ms"] == 500.0
    desk.press("unlink")
    assert desk.rows(d.links) == [] and w.session.doc.mix["t"].insert_effects
    d.source.setCurrentIndex(d.source.findData("master"))
    desk.press("publish")
    assert d.status.text() == "이펙터가 없습니다"


def test_song_rows_edit_find_sort_relink_and_duplicate(desk):
    d, w, c = desk.d, desk.w, desk.c
    c.create(desk.tmp, "공간")
    base = desk.tmp / "공간" / "projects"
    for n in ("나비", "가을"):
        w.create_project(base, n)
        c.add(w.session.root)
    w.close_project()
    desk.settle()
    d.table.selectRow(0)
    d.state.setCurrentIndex(d.state.findData("done"))
    d.state.activated.emit(d.state.currentIndex())
    desk.settle()
    d.tags.setText("숲, 1막, 숲")
    d.tags.editingFinished.emit()
    desk.settle()
    assert desk.rows(d.table)[0][:3] == ["나비", "완성", "숲, 1막"]
    d.search.setText("1막")
    assert [r[0] for r in desk.rows(d.table)] == ["나비"] and not d.buttons["down"].isEnabled()
    d.search.clear()
    d.sort.setCurrentIndex(d.sort.findData("name"))
    assert [r[0] for r in desk.rows(d.table)] == ["가을", "나비"]
    d.sort.setCurrentIndex(0)
    d.table.selectRow(0)
    desk.press("down")
    assert [r[0] for r in desk.rows(d.table)] == ["가을", "나비"]

    shutil.copytree(base / "가을", base / "가을 2")
    desk.yes, desk.dirs = False, [base / "가을 2"]
    desk.press("add_song")
    assert d.table.rowCount() == 2 and "프로젝트 ID가 같습니다" in desk.asked[-1]
    desk.yes, desk.dirs = True, [base / "가을 2"]
    desk.press("add_song")
    assert d.table.rowCount() == 3

    (base / "나비").rename(base / "나비 옮김")
    desk.press("refresh")
    assert desk.rows(d.table)[1][1] == "폴더 없음"
    d.table.selectRow(1)
    desk.press("open_song")
    assert "폴더가 없습니다" in d.status.text() and w.session is None
    desk.press("relink")
    assert desk.rows(d.table)[1][1] == "완성" and WorkspaceStore.open(desk.tmp / "공간").ws.projects[1].path == "projects/나비 옮김"
    desk.press("remove_song")
    assert d.table.rowCount() == 2 and (base / "나비 옮김").is_dir()


def test_versions_and_world(desk):
    d, w, c = desk.d, desk.w, desk.c
    w.create_project(desk.tmp, "곡")
    desk.settle()
    d.tabs.setCurrentIndex(2)                       # 버전은 작업 공간 없이도 쓴다
    desk.texts = ["초안"]
    desk.press("save_version")
    w.run_command(AddTrack(Track(id="n", name="새 트랙")))
    desk.press("restore_version")
    assert "n" not in w.session.doc.tracks and [r[0][:5] for r in desk.rows(d.versions)] == ["되돌리기 ", "초안"] and w.session.history.is_modified
    w.run_command(AddTrack(Track(id="m", name="또")))       # 되돌린 문서가 화면에 이어져 있다
    assert w.actions_["edit.undo"].isEnabled() and "m" in w.timeline.canvas.doc.tracks
    d.versions.selectRow(1)
    desk.press("delete_version")
    assert d.versions.rowCount() == 1
    c.create(desk.tmp, "공간")
    d.world["characters"].setPlainText("기사 엘린\n밤의 왕")
    desk.press("save_world")
    c.open(desk.tmp / "공간")
    assert d.world["characters"].toPlainText() == "기사 엘린\n밤의 왕"


def test_outside_change_is_reported_and_reloaded(desk):
    d, c = desk.d, desk.c
    c.create(desk.tmp, "공간")
    other = WorkspaceStore.open(desk.tmp / "공간")
    other.update(name="바뀐 이름")
    desk.press("save_world")
    assert "다른 창에서" in d.status.text() and "바뀐 이름" in d.head.text()


def test_last_workspace_opens_again_and_labels_are_korean(desk, make_window):
    desk.c.create(desk.tmp, "공간")
    assert desk.w.ctx.settings.data.last_workspace == str(desk.tmp / "공간")
    d = desk.d
    texts = [x.text() for x in d.findChildren(QPushButton)] + [x.text() for x in d.findChildren(QLabel)]
    texts += [t.horizontalHeaderItem(i).text() for t in (d.table, d.shared, d.links, d.versions) for i in range(t.columnCount())]
    assert [t for t in texts if t and not re.search("[가-힣]", t)] == [] and [t for t in texts if "workspace." in t] == []
    desk.w.resize(900, 600)
    d.resize(860, 520)
    for i in range(d.tabs.count()):
        d.tabs.setCurrentIndex(i)
        desk.qapp.processEvents()
        for b in d.tabs.currentWidget().findChildren(QPushButton):
            assert b.width() >= b.sizeHint().width() - 1 and d.rect().contains(b.mapTo(d, b.rect().bottomRight())), b.text()
