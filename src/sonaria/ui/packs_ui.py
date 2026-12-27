"""팩 관리 화면과 설치기·색인·프로젝트를 잇는다. 파일과 통신은 작업 스레드에서 한다."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QFileDialog, QMessageBox

from ..core.errors import SonariaError
from ..core.strings import tr
from ..library.download import download
from ..library.packs import PackStore
from .dialogs.packs import PackDialog


class PackController:
    def __init__(self, library):
        self.lib = library
        self.w, self.ctx = library.w, library.ctx
        self._store: PackStore | None = None
        self.dlg: PackDialog | None = None
        self.handle = None
        self.ssl_context = None     # 시험용 서버의 인증서. 평소에는 시스템 인증서로 확인한다

    @property
    def store(self) -> PackStore:
        root = Path(self.ctx.settings.data.library_dir or self.ctx.paths.data / "library" / "packs")
        if self._store is None or self._store.root != root.resolve():
            self._store = PackStore(self.lib.index, root)
        return self._store

    def show(self) -> PackDialog:
        if self.dlg is None:
            d = self.dlg = PackDialog(self.lib.dlg or self.w)
            d.install_requested.connect(self._pick_pack)
            d.download_requested.connect(self.download)
            d.verify_requested.connect(self.verify)
            d.move_requested.connect(self._pick_move)
            d.remove_requested.connect(self._ask_remove)
            d.folder_requested.connect(self._pick_folder)
            d.cancel_requested.connect(self.cancel)
            self._timer = QTimer(d, interval=100)
            self._timer.timeout.connect(self._tick)
            store = self.store
            self._submit("task.pack_recover", lambda tok, prog: store.recover(), self._recovered)
        self.refresh()
        self.dlg.show()
        self.dlg.raise_()
        return self.dlg

    def _say(self, text: str) -> None:
        (self.dlg.status.setText if self.dlg else self.lib._say)(text)

    def refresh(self) -> None:
        if self.dlg is not None:
            self.dlg.set_folder(str(self.store.root))
            self.dlg.set_rows(self.store.packs())
        self.lib.refresh()

    def _tick(self) -> None:
        h = self.handle
        self.dlg.set_busy(h is not None and h.active, h.progress if h else 0.0)
        if h is None or not h.active:
            self._timer.stop()

    def _submit(self, key: str, fn, ok):
        if self.handle is not None and self.handle.active:
            self._say(tr("library.pack.busy"))
            return None

        def done(h):
            if h.state == "done":
                ok(h.result)
            elif h.state == "cancelled":
                self._say(tr("library.cancelled"))
            else:
                e = h.exception
                self._say(e.message if isinstance(e, SonariaError) else tr("error.os", detail=type(e).__name__))
            if self.dlg is not None:
                self.dlg.set_busy(False)
            self.refresh()

        self._say(tr(key))
        self.handle = self.ctx.tasks.submit(key, fn, on_done=done)
        if self.dlg is not None:
            self.dlg.set_busy(True)
            self._timer.start()
        return self.handle

    def cancel(self) -> None:
        if self.handle is not None:
            self.handle.token.cancel()

    def _recovered(self, r: dict) -> None:
        n = len(r["finished"]) + len(r["adopted"])
        self._say(tr("library.pack.recovered", count=n) if n else "")

    # ------------------------------------------------------------ 설치
    def _pick_pack(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self.dlg, tr("library.pack.install"), "", tr("library.pack.filter"))
        if path:
            self.install(path)

    def _installed(self, r) -> None:
        self._say(tr("library.pack.installed" if r[1] else "library.pack.already"))

    def install(self, path: str):
        store = self.store
        return self._submit("task.pack_install", lambda tok, prog: store.install(Path(path), tok, prog), self._installed)

    def download(self, url: str, sha256: str):
        store, folder = self.store, self.ctx.paths.data / "library" / "downloads"

        def run(tok, prog):
            f = download(url, sha256, folder, tok, lambda v: prog(v * 0.7), self.ssl_context)
            r = store.install(f, tok, lambda v: prog(0.7 + v * 0.3))
            f.unlink(missing_ok=True)
            return r
        return self._submit("task.pack_download", run, self._installed)

    # ------------------------------------------------------------ 검사·이동·제거
    def verify(self, row: dict):
        store = self.store

        def ok(bad):
            self._say("\n".join([tr("library.pack.verify_bad", count=len(bad)), *bad[:5]]) if bad else tr("library.pack.verify_ok"))
        return self._submit("task.pack_verify", lambda tok, prog: store.verify(row["key"], tok, prog), ok)

    def _pick_move(self, row: dict) -> None:
        path = QFileDialog.getExistingDirectory(self.dlg, tr("library.pack.move"), str(self.store.root))
        if path:
            self.move(row, path)

    def users(self, row: dict) -> int:
        """지금 연 프로젝트에서 이 팩의 파일을 쓰는 악기 수."""
        s = self.w.session
        return 0 if s is None else sum(1 for i in s.doc.instruments.values()
                                       if i.source_kind == "file" and Path(i.source).is_relative_to(row["path"]))

    def move(self, row: dict, folder: str):
        store, used = self.store, self.users(row)
        return self._submit("task.pack_move", lambda tok, prog: store.move(row["key"], Path(folder), tok, prog),
                            lambda _r: self._say(tr("library.pack.moved_used" if used else "library.pack.moved", count=used)))

    def _ask_remove(self, row: dict) -> None:
        used = self.users(row)
        text = tr("library.pack.remove_ask", name=row["name"], version=row["version"])
        if used:
            text += "\n" + tr("library.pack.remove_used", count=used)
        if QMessageBox.question(self.dlg, tr("library.pack.remove"), text) == QMessageBox.Yes:
            self.remove(row)

    def remove(self, row: dict):
        store = self.store
        return self._submit("task.pack_remove", lambda tok, prog: store.remove(row["key"]),
                            lambda _r: self._say(tr("library.pack.removed")))

    def _pick_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(self.dlg, tr("library.pack.folder"), str(self.store.root))
        if path:
            self.set_folder(path)

    def set_folder(self, path: str) -> None:
        """새로 설치할 자리만 바꾼다. 이미 설치한 팩은 그대로 있고 이동으로 옮긴다."""
        self.ctx.settings.update(library_dir=str(Path(path).resolve()))
        self._say(tr("library.pack.folder_changed"))
        self.refresh()
