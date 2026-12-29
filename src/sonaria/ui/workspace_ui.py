"""작업 공간 창과 저장 계층, 열린 프로젝트를 잇는다. 곡 요약은 작업 스레드에서 읽는다."""
from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox

from ..commands.shared import LinkShared, PlaceShared, SetVersions, SyncShared, UnlinkShared
from ..core.errors import SonariaError, StorageError
from ..core.strings import tr
from ..model.entities import MOTIF_RELATIONS, World
from ..model.shared import MASTER, chain_of, digest, has_files, link_state, live_links, motif_of
from ..storage.workspace import WorkspaceStore
from .dialogs.workspace import WorkspaceDialog


class WorkspaceController:
    def __init__(self, window):
        self.w, self.ctx = window, window.ctx
        self.store: WorkspaceStore | None = None
        self.dlg: WorkspaceDialog | None = None
        self.items: dict = {}
        self._ticket = 0
        self.loading = False    # 곡 목록을 읽는 중
        self._timer = QTimer(window, singleShot=True, interval=200)
        self._timer.timeout.connect(self._doc_changed)

    # ------------------------------------------------------------ 창
    def show(self) -> WorkspaceDialog:
        if self.dlg is None:
            self.dlg = WorkspaceDialog(self.w)
            self.dlg.act.connect(self._act)
            last = self.ctx.settings.data.last_workspace
            if self.store is None and last and Path(last).is_dir():
                self._try(lambda: self._use(WorkspaceStore.open(Path(last))))
        self.refresh()
        self.dlg.show()
        self.dlg.raise_()
        return self.dlg

    def _act(self, name: str) -> None:
        self._try(getattr(self, "do_" + name))

    def _try(self, fn):
        """오류를 창 아래 줄에 적는다. 작업 공간이 밖에서 바뀌었으면 새 내용이 보이도록 다시 읽는다."""
        try:
            return fn()
        except SonariaError as e:
            self._say(e.messages()[0] if hasattr(e, "messages") else e.message)
            if e.code == "error.workspace.changed":
                self.refresh()
        except OSError as e:
            self._say(tr("error.os", detail=type(e).__name__))
        return None

    def _say(self, text: str) -> None:
        if self.dlg is not None:
            self.dlg.status.setText(text)

    def _ask(self, text: str) -> bool:
        return QMessageBox.question(self.dlg or self.w, tr("workspace.title"), text) == QMessageBox.Yes

    def _name(self, label: str, value: str = "") -> str:
        t, ok = QInputDialog.getText(self.dlg or self.w, tr("workspace.title"), tr(label), text=value)
        return t.strip() if ok else ""

    def _folder(self) -> Path | None:
        d = QFileDialog.getExistingDirectory(self.dlg or self.w, tr("dialog.choose_folder"), str(self.store.root) if self.store else self.w._default_dir())
        return Path(d) if d else None

    @property
    def doc(self):
        return self.w.session.doc if self.w.session else None

    def _use(self, store: WorkspaceStore) -> None:
        self.store = store
        self.ctx.settings.update(last_workspace=str(store.root))
        for k, e in self.dlg.world.items() if self.dlg else ():
            e.setPlainText(getattr(store.ws.world, k))
        self._say("")

    def refresh(self) -> None:
        d = self.dlg
        if d is None:
            return
        on = self.store is not None
        d.head.setText(tr("workspace.head", name=self.store.ws.name, path=str(self.store.root)) if on else tr("workspace.none"))
        for n, b in d.buttons.items():
            if n not in ("create", "open_ws", "save_version", "restore_version", "delete_version"):
                b.setEnabled(on)
        self._show_versions()
        if not on:
            d.set_songs([])
            self._show_shared()
            return
        self._ticket += 1
        self.loading = True
        ticket, store = self._ticket, self.store

        def done(h):
            if ticket == self._ticket:
                self.loading = False
            if ticket == self._ticket and self.store is store:
                if h.state == "done":
                    d.set_songs(h.result)
                self._show_shared()

        self.ctx.tasks.submit("task.workspace_read", lambda tok, prog: store.songs(), on_done=done)

    def on_doc_changed(self) -> None:
        """페이더를 끄는 동안 바뀔 때마다 파일을 읽지 않도록 모아서 한 번만 고친다."""
        if self.dlg is not None and self.dlg.isVisible():
            self._timer.start()

    def _doc_changed(self) -> None:
        self._show_shared()
        self._show_versions()

    # ------------------------------------------------------------ 작업 공간
    def do_create(self) -> None:
        if (name := self._name("workspace.ask.name")) and (d := self._folder()):
            self.create(d, name)

    def create(self, parent: Path, name: str) -> None:
        self._use(WorkspaceStore.create(parent, name))
        self.refresh()

    def do_open_ws(self) -> None:
        if d := self._folder():
            self.open(d)

    def open(self, path: Path) -> None:
        self._use(WorkspaceStore.open(path))
        self.refresh()

    def do_refresh(self) -> None:
        if self.store:
            self._use(WorkspaceStore.open(self.store.root))
        self.refresh()

    def do_save_world(self) -> None:
        self.store.update(world=World(**{k: e.toPlainText() for k, e in self.dlg.world.items()}))
        self._say(tr("workspace.saved"))

    # ------------------------------------------------------------ 곡
    def do_new_song(self) -> None:
        name = self._name("field.project_name")
        if name and self.w._confirm_discard():
            s = self.w.create_project(self.store.root / "projects", name)
            if s is not None:
                self.add(s.root)

    def do_add_song(self) -> None:
        if d := self._folder():
            self.add(d)

    def do_add_current(self) -> None:
        if self.w.session is None:
            raise StorageError("error.workspace.no_open_song")
        self.add(self.w.session.root)

    def add(self, root: Path) -> bool:
        try:
            self.store.add(root)
        except StorageError as e:
            if e.code != "error.workspace.duplicate_id":
                raise
            if self.w.session is not None and self.w.session.root == Path(root).resolve():
                raise StorageError("error.workspace.close_first") from e
            if not self._ask(e.message + "\n\n" + tr("workspace.ask.renew")):
                return False
            self.store.renew_id(root)
            self.store.add(root)
        self.refresh()
        return True

    def do_open_song(self) -> None:
        if s := self.dlg.song():
            if s.state in ("missing", "other"):
                raise StorageError("error.workspace.song_missing")
            self.w.open_project(str(s.root))

    def do_relink(self) -> None:
        """먼저 작업 공간 안에서 찾고, 없으면 폴더를 묻는다."""
        found = self.store.find_moved()
        for pid, root in found:
            self.store.relink(pid, root)
        s = self.dlg.song()
        if found:
            self._say(tr("workspace.relinked", n=len(found)))
        elif s and (d := self._folder()):
            self.store.relink(s.entry.project_id, d)
            self._say(tr("workspace.relinked", n=1))
        self.refresh()

    def do_up(self) -> None:
        self._move(-1)

    def do_down(self) -> None:
        self._move(1)

    def _move(self, step: int) -> None:
        self.store.move(self.dlg.song().entry.project_id, step)
        self.refresh()

    def do_set_status(self) -> None:
        if s := self.dlg.song():
            self.store.change(s.entry.project_id, status=self.dlg.state.currentData())
            self.refresh()

    def do_set_tags(self) -> None:
        s = self.dlg.song()
        tags = list(dict.fromkeys(t.strip()[:40] for t in self.dlg.tags.text().split(",") if t.strip()))[:20]
        if s and tuple(tags) != s.entry.tags:
            self.store.change(s.entry.project_id, tags=tags)
            self.refresh()

    def do_remove_song(self) -> None:
        if (s := self.dlg.song()) and self._ask(tr("workspace.ask.remove", name=s.name)):
            self.store.remove(s.entry.project_id)
            self.refresh()

    # ------------------------------------------------------------ 공유 자료
    def _show_shared(self) -> None:
        d, doc = self.dlg, self.doc
        kind = d.kind.currentData()
        self.items = {}
        broken = []
        for k in ("motif", "chain") if self.store else ():
            got = self.store.items(k)
            self.items.update({i.id: i for i in got.items})
            broken += got.broken
        if broken:
            self._say(tr("workspace.broken_items", names=", ".join(broken)))
        rows = []
        for i in self.items.values():
            if i.kind == kind:
                src = self.items.get(i.derived_from) if i.derived_from else None
                rel = tr("workspace.relation_of", relation=tr(f"workspace.relation.{i.relation or 'other'}"), name=src.name if src else tr("workspace.gone")) \
                    if i.derived_from else ""
                rows.append((i.id, [i.name, rel, str(len(self.store.impact(i, d.songs_)))]))
        d.set_shared(rows)
        links = live_links(doc) if doc else []
        d.set_links([((k.kind, k.local_id), [self.items[k.shared_id].name if k.shared_id in self.items else tr("workspace.gone"), self._place(k),
                                             tr(f"workspace.link.{link_state(doc, k, self.items.get(k.shared_id))}")]) for k in links])
        if doc is None:
            d.set_sources([])
        elif kind == "motif":
            d.set_sources([(p.id, p.name) for p in doc.extensions.composition.patterns])
        else:
            d.set_sources([*((t, doc.tracks[t].name) for t in doc.track_order), (MASTER, tr("workspace.master"))])
        self.do_picked()

    def _place(self, link) -> str:
        if link.local_id == MASTER:
            return tr("workspace.master")
        if link.kind == "chain":
            return self.doc.tracks[link.local_id].name
        return next(p.name for p in self.doc.extensions.composition.patterns if p.id == link.local_id)

    def do_kind(self) -> None:
        self._show_shared()

    def do_picked(self) -> None:
        d, it, link = self.dlg, self._item(), self._link()
        d.impact.setText(self._impact_text(it) if it else "")
        ok = it is not None and self.doc is not None
        for n, on in (("publish", self.store is not None and d.source.currentIndex() >= 0), ("place_link", ok), ("place_copy", ok), ("rename", it is not None),
                      ("relate", it is not None and it.kind == "motif"), ("delete_shared", it is not None), ("unlink", link is not None),
                      ("pull", link is not None and link.shared_id in self.items), ("push", link is not None and link.shared_id in self.items)):
            d.buttons[n].setEnabled(on)

    def _item(self):
        return self.items.get(self.dlg.shared_id())

    def _link(self):
        key = self.dlg.link_key()
        return next((k for k in live_links(self.doc) if (k.kind, k.local_id) == tuple(key)), None) if key and self.doc else None

    def _impact_text(self, item) -> str:
        imp = self.store.impact(item, self.dlg.songs_)
        if not imp:
            return tr("workspace.impact_none")
        return tr("workspace.impact", n=len(imp), names=", ".join(tr("workspace.impact_song", name=i.song.name, places=i.places, stale=i.stale) for i in imp))

    def _from_song(self, kind: str, local_id: str, name: str = "", **kw):
        """이 곡의 음형이나 체인으로 공유본을 만든다."""
        doc = self.doc
        if kind == "motif":
            p = next(p for p in doc.extensions.composition.patterns if p.id == local_id)
            return motif_of(p, name, **kw)
        m = doc.master if local_id == MASTER else doc.mix.get(local_id)
        fx = m.insert_effects if m else ()
        if has_files(fx):
            raise StorageError("error.shared.chain_has_files")
        if not fx:
            raise StorageError("error.shared.empty_chain")
        return chain_of(fx, name, **kw)

    def do_publish(self) -> None:
        kind, local = self.dlg.kind.currentData(), self.dlg.source.currentData()
        self._from_song(kind, local, "x")       # 이름을 묻기 전에 등록할 수 있는지 본다
        if name := self._name("workspace.ask.item_name", self.dlg.source.currentText()):
            item = self.store.put(self._from_song(kind, local, name[:120]))
            self.w.run_command(LinkShared(item, local))
            self.refresh()

    def do_place_link(self) -> None:
        self._place_item(True)

    def do_place_copy(self) -> None:
        self._place_item(False)

    def _place_item(self, link: bool) -> None:
        it = self._item()
        if self.w.run_command(PlaceShared(it, link=link, target=self.dlg.source.currentData() if it.kind == "chain" else None)):
            self._say(tr("workspace.placed_link" if link else "workspace.placed_copy", name=it.name))
        self._show_shared()

    def do_rename(self) -> None:
        it = self._item()
        if name := self._name("workspace.ask.item_name", it.name):
            self.store.put(it.model_copy(update={"name": name[:120]}), expect=digest(it))
            self.refresh()

    def do_relate(self) -> None:
        it = self._item()
        others = [i for i in self.items.values() if i.kind == "motif" and i.id != it.id and not self._descends(i, it.id)]
        if not others:
            raise StorageError("error.workspace.no_origin")
        names = [tr("workspace.no_relation"), *(f"{n + 1}. {i.name}" for n, i in enumerate(others))]
        pick, ok = QInputDialog.getItem(self.dlg, tr("workspace.title"), tr("workspace.ask.origin"), names, 0, False)
        if not ok:
            return
        new = {"derived_from": None, "relation": None}
        if (k := names.index(pick)) > 0:
            labels = [tr(f"workspace.relation.{r}") for r in MOTIF_RELATIONS]
            rel, ok = QInputDialog.getItem(self.dlg, tr("workspace.title"), tr("workspace.ask.relation"), labels, 0, False)
            if not ok:
                return
            new = {"derived_from": others[k - 1].id, "relation": MOTIF_RELATIONS[labels.index(rel)]}
        self.store.put(it.model_copy(update=new), expect=digest(it))
        self.refresh()

    def _descends(self, item, root_id: str) -> bool:
        """item이 root_id의 변주이거나 변주의 변주인가. 관계가 고리가 되지 않게 한다."""
        seen = set()
        while item is not None and item.id not in seen:
            if item.derived_from == root_id:
                return True
            seen.add(item.id)
            item = self.items.get(item.derived_from)
        return False

    def do_delete_shared(self) -> None:
        it = self._item()
        if self._ask(tr("workspace.ask.delete", name=it.name) + "\n\n" + self._impact_text(it)):
            self.store.drop(it)
            self.refresh()

    def do_pull(self) -> None:
        link = self._link()
        it = self.items[link.shared_id]
        if link_state(self.doc, link, it) in ("edited", "both") and not self._ask(tr("workspace.ask.pull", name=it.name)):
            return
        self.w.run_command(SyncShared(link, it))
        self._show_shared()

    def do_push(self) -> None:
        """이 곡의 내용으로 공유본을 바꾼다. 다른 곡은 그대로이고, 그 곡에서 '공유본 받기'를 눌러야 바뀐다."""
        link = self._link()
        it = self.items[link.shared_id]
        new = self._from_song(link.kind, link.local_id, it.name, id=it.id, derived_from=it.derived_from, relation=it.relation)
        if self._ask(tr("workspace.ask.push", name=it.name) + "\n\n" + self._impact_text(it)):
            self.w.run_command(LinkShared(self.store.put(new, expect=digest(it)), link.local_id))
            self.refresh()

    def do_unlink(self) -> None:
        link = self._link()
        self.w.run_command(UnlinkShared(link.kind, link.local_id))
        self._show_shared()

    # ------------------------------------------------------------ 곡 버전
    def _show_versions(self) -> None:
        doc = self.doc
        self.dlg.ver_note.setText(tr("workspace.versions_of", name=doc.info.name) if doc else tr("error.workspace.no_open_song"))
        self.dlg.set_versions(doc.extensions.branches if doc else ())
        for n in ("save_version", "restore_version", "delete_version"):
            self.dlg.buttons[n].setEnabled(doc is not None and (n == "save_version" or self.dlg.version_id() is not None))

    def do_save_version(self) -> None:
        if name := self._name("workspace.ask.version_name"):
            self.w.session.save_version(name[:120])
            self.w._update_title()
            self.refresh()

    def do_restore_version(self) -> None:
        v = next(b for b in self.doc.extensions.branches if b.id == self.dlg.version_id())
        if self._ask(tr("workspace.ask.restore", name=v.name)):
            self.w.audio.stop()
            self.w.session.restore_version(v.id, tr("workspace.before_restore", time=time.strftime("%m-%d %H:%M")))
            self.w._bind_doc()
            self._show_shared()
            self._show_versions()

    def do_delete_version(self) -> None:
        """이름만 지운다. 세대 파일은 다음 저장 때 오래된 세대로 정리된다."""
        vid = self.dlg.version_id()
        self.w.run_command(SetVersions(tuple(b for b in self.doc.extensions.branches if b.id != vid)))
        self._show_versions()
