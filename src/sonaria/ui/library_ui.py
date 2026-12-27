"""라이브러리 관리자 화면과 색인·명령·오디오 서비스를 잇는다. 파일을 읽는 일은 작업 스레드에서 한다."""
from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QFileDialog, QInputDialog

from ..audio.compile import resolve_instrument_path
from ..commands.edits import AssignInstrument, RelinkInstrument, SetComposeMode
from ..core.errors import SonariaError
from ..core.strings import tr
from ..library.index import LibraryIndex
from ..commands.frets import technique_issues
from ..library.knowledge import KnowledgeBase, NoteIssue, check_articulations, check_gestures, check_notes
from ..library.preview import play_preview
from ..library.scan import SFZ_EXT, SUPPORTED, scan_file
from ..library.targets import load_targets, progress, totals
from ..library.wavinst import make_instrument, read_wav
from ..model.entities import Instrument, new_id
from ..storage.resources import check_resources
from .dialogs.library import LibraryDialog, TargetDialog
from .packs_ui import PackController

log = logging.getLogger("sonaria.ui.library")


# 편집하는 동안의 검사는 GUI 스레드에서 한다. 이보다 음표가 많은 트랙은 배정할 때와 검사 버튼으로만 본다
LIVE_LIMIT = 5000
LIVE_DELAY_MS = 300


class LibraryController:
    def __init__(self, window):
        self.w = window
        self.ctx = window.ctx
        self._index: LibraryIndex | None = None
        self._kb: KnowledgeBase | None = None
        self.dlg: LibraryDialog | None = None
        self._preview = None
        self._sfz_ok: dict[Path, float] = {}      # 샘플이 모두 있던 SFZ와 그때의 수정 시각
        self.packs = PackController(self)
        self._live = QTimer(window, singleShot=True, interval=LIVE_DELAY_MS)
        self._live.timeout.connect(self.check_live)

    @property
    def index(self) -> LibraryIndex:
        if self._index is None:
            self._index = LibraryIndex(self.ctx.paths.data / "library" / "index.sqlite")
            if self._index.recovered is not None:
                self._say(tr("library.index_recovered", path=self._index.recovered.name))
        return self._index

    @property
    def kb(self) -> KnowledgeBase:
        if self._kb is None:
            self._kb = KnowledgeBase(self.ctx.paths.resources)
        return self._kb

    def _say(self, text: str) -> None:
        if self.dlg is not None:
            self.dlg.status.setText(text)
        else:
            self.w.statusBar().showMessage(text, 8000)

    # ------------------------------------------------------------ 화면
    def show(self) -> LibraryDialog | None:
        if self.dlg is None:
            try:
                self.index
            except (SonariaError, OSError) as e:
                self._say(getattr(e, "message", str(e)))
                return None
            d = self.dlg = LibraryDialog([(p["id"], p["name"]) for p in self.kb.profiles.values()], self.w)
            d.filter_changed.connect(lambda *_: self.refresh())
            d.add_file.connect(self._pick_file)
            d.add_folder.connect(self._pick_folder)
            d.preview_requested.connect(self.preview)
            d.assign_requested.connect(self.assign)
            d.relink_requested.connect(self._pick_relink)
            d.remove_requested.connect(self.remove)
            d.profile_changed.connect(self.set_profile)
            d.mode_changed.connect(lambda m: self.w.run_command(SetComposeMode(m)))
            d.project_relink_requested.connect(self.relink_project)
            d.targets_requested.connect(self.show_targets)
            d.packs_requested.connect(lambda: self.packs.show())
            d.finished.connect(lambda _r: self.stop_preview())
        self.refresh()
        self.dlg.show()
        self.dlg.raise_()
        return self.dlg

    def refresh(self) -> None:
        d = self.dlg
        if d is None:
            return
        s = self.w.session
        t = s.doc.tracks.get(self.w.sel_track or "") if s else None
        d.set_rows(self.index.search(d.search.text(), d.engine.currentData(), d.state.currentData()))
        d.set_project(s.doc.extensions.library.compose_mode if s else None, t is not None and t.kind == "instrument")

    def _submit(self, key: str, fn, ok) -> None:
        def done(h):
            if h.state == "done":
                ok(h.result)
            elif h.state == "cancelled":
                self._say(tr("library.cancelled"))
            else:
                e = h.exception
                self._say(e.message if isinstance(e, SonariaError) else tr("error.os", detail=type(e).__name__))
            self.refresh()

        self._say(tr(key))
        return self.ctx.tasks.submit(key, fn, on_done=done)

    # ------------------------------------------------------------ 등록·연결
    def _filter(self) -> str:
        return tr("library.file_filter", ext=" ".join(f"*{e}" for e in (*SUPPORTED, ".wav")))

    def _pick_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self.dlg, tr("library.add_file"), "", self._filter())
        if path and path.lower().endswith(".wav"):
            self._ask_wav(path)
        elif path:
            self.register(path)

    def _ask_wav(self, path: str) -> None:
        """WAV에는 음높이가 적혀 있지 않은 일이 많다. 추측하지 않고 사용자에게 묻는다."""
        from .panels.piano_roll import pitch_name

        try:
            root = read_wav(Path(path)).root
        except (SonariaError, OSError) as e:
            self._say(getattr(e, "message", str(e)))
            return
        names = [pitch_name(k) for k in range(128)]
        name, ok = QInputDialog.getItem(self.dlg, tr("library.wav.title"), tr("library.wav.root_known" if root is not None else "library.wav.root"),
                                        names, 60 if root is None else root, False)
        if ok:
            self.register_wav(path, names.index(name))

    def register_wav(self, path: str, root: int):
        folder = self.ctx.paths.data / "library" / "wav"
        return self._submit("task.library_scan", lambda tok, prog: self.index.register(make_instrument(Path(path), folder, root, tok), tok),
                            lambda r: self._say(tr("library.wav.added" if r[1] else "library.already")))

    def show_targets(self) -> TargetDialog:
        rows = progress(load_targets(self.ctx.paths.resources), self.index.search(), self.kb.profiles)
        d = TargetDialog(rows, totals(rows), self.dlg)
        d.show()
        return d

    def _pick_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(self.dlg, tr("library.add_folder"))
        if path:
            self.register(path)

    def register(self, path: str):
        p = Path(path)
        if p.is_dir():
            def ok(r):
                text = tr("library.folder_done", added=len(r["added"]), known=len(r["known"]), failed=len(r["failed"]))
                self._say("\n".join([text, *(f"{Path(f).name}: {why}" for f, why in r["failed"][:5])]))
            return self._submit("task.library_scan", lambda tok, prog: self.index.register_folder(p, tok, prog), ok)
        return self._submit("task.library_scan", lambda tok, prog: self.index.register(p, tok),
                            lambda r: self._say(tr("library.added" if r[1] else "library.already")))

    def _pick_relink(self, row: dict) -> None:
        path, _ = QFileDialog.getOpenFileName(self.dlg, tr("library.relink"), Path(row["path"]).name, self._filter())
        if path:
            self.relink(row, path)

    def relink(self, row: dict, path: str):
        return self._submit("task.library_scan", lambda tok, prog: self.index.relink(row["file_id"], Path(path), tok),
                            lambda _r: self._say(tr("library.relinked")))

    def remove(self, row: dict) -> None:
        self.index.remove(row["file_id"])
        self._say(tr("library.removed"))
        self.refresh()

    def set_profile(self, row: dict, profile_id: str) -> None:
        self.index.set_profile(row["id"], profile_id)
        self.refresh()

    # ------------------------------------------------------------ 프로젝트
    def assign(self, row: dict) -> bool:
        s = self.w.session
        tid = self.w.sel_track
        if s is None or tid is None:
            self._say(tr("library.no_track"))
            return False
        inst = Instrument(id=new_id(), name=row["name"][:128], engine=row["engine"], source_kind="file", source=row["path"],
                          bank=row["bank"], program=row["program"], sha256=row["sha256"],
                          keyswitches=[{"key": k, "name": n[:64], "default": k == row["caps"].get("keyswitch_default")}
                                       for k, n in row["caps"].get("keyswitches", ()) if n and 0 <= k <= 127])
        if not self.w.run_command(AssignInstrument(tid, inst, row["profile_id"])):
            return False
        self._say("\n".join([tr("library.assigned", track=s.doc.tracks[tid].name, name=row["name"]), *self.issue_texts(tid)]))
        self.refresh()
        return True

    def issues(self, track_id: str) -> list:
        """이 트랙의 음표를 배정한 음원과 악기 지식으로 검사한다."""
        doc = self.w.session.doc
        t = doc.tracks[track_id]
        inst = doc.instruments.get(t.instrument_id or "")
        if inst is None:
            return []
        lib = doc.extensions.library
        caps = next((r["caps"] for r in self.index.search(engine=inst.engine)
                     if r["sha256"] == inst.sha256 and (r["bank"], r["program"]) == (inst.bank, inst.program)), None)
        if inst.engine == "synth":
            caps = {"key_low": 0, "key_high": 127, "keyswitches": ()}
        clips = {c.id: c for c in doc.clips.values() if c.track_id == track_id}
        notes = [(n.id, n.pitch, clips[n.clip_id].start_tick + n.start_tick, clips[n.clip_id].start_tick + n.start_tick + n.length_tick)
                 for n in doc.notes.values() if n.clip_id in clips]
        art = {n[0]: e.articulation for n in notes if (e := doc.expressions.get(n[0])) is not None and e.articulation}
        return check_notes(notes, caps, self.kb.profiles.get(lib.profiles.get(inst.id, "")), lib.compose_mode) + check_articulations(art, caps) + \
            check_gestures(notes, art, caps, {n.id for n in doc.notes.values() if n.clip_id in clips and any(x.target == "bend" for x in clips[n.clip_id].controls)}
                           if any(clips[c].controls for c in clips) else set()) + \
            (self._techniques(doc, track_id, inst, clips) if art and lib.compose_mode == "realistic" else [])

    @staticmethod
    def _techniques(doc, track_id: str, inst, clips) -> list:
        """기타·베이스 트랙에서 운지와 맞지 않는 주법. 튜닝을 정했거나 GM 기타·베이스 음색이면 현악기로 본다."""
        if track_id not in doc.extensions.composition.tunings and not (inst.engine == "fluidsynth" and inst.bank == 0 and 24 <= inst.program <= 39):
            return []
        by: dict[str, list[str]] = {}
        for c in clips:
            for k, ids in technique_issues(doc, c).items():
                by.setdefault(k, []).extend(ids)
        return [NoteIssue(f"technique_{k}", "warning", tuple(v), {"count": len(v)}) for k, v in sorted(by.items())]

    def issue_texts(self, track_id: str) -> list[str]:
        return [self._issue_text(i) for i in self.issues(track_id)]

    @staticmethod
    def _issue_text(i) -> str:
        from .panels.piano_roll import pitch_name

        p = {k: pitch_name(v) if k in ("low", "high", "midi") else v for k, v in i.params.items()}
        return " ".join([tr(f"library.issue.{i.code}", **p), *(f"({c})" for c in i.conditions)])

    # ------------------------------------------------------------ 편집하는 동안
    def schedule_check(self) -> None:
        """편집이 멈추고 조금 뒤에 한 번 검사한다. 끌거나 연속으로 고칠 때마다 검사하지 않는다."""
        self._live.start()

    def check_live(self) -> None:
        """피아노 롤에 연 클립의 트랙을 검사해 걸린 음표에 표시하고, 상태 막대에 요약을 둔다. 음표는 고치지 않는다."""
        s, canvas, label = self.w.session, self.w.piano.canvas, self.w.lbl_issues
        c = canvas.clip()
        marks: dict[str, tuple[str, str]] = {}
        text = tip = ""
        if s is not None and c is not None and s.doc.tracks[c.track_id].instrument_id:
            if sum(len(s.doc.notes_by_clip.get(x, ())) for x in s.doc.clips_by_track.get(c.track_id, ())) > LIVE_LIMIT:
                text = tr("library.live.too_many", limit=LIVE_LIMIT)
            else:
                try:
                    found = self.issues(c.track_id)
                except (SonariaError, OSError):         # 색인을 열지 못하면 검사만 쉰다. 편집은 막지 않는다
                    found = []
                lines = []
                for i in found:
                    lines.append(self._issue_text(i))
                    for nid in i.note_ids:
                        level, was = marks.get(nid, ("info", ""))
                        marks[nid] = ("warning" if "warning" in (level, i.level) else "info", f"{was}\n{lines[-1]}".strip())
                if lines:
                    text, tip = tr("library.live.summary", count=len(marks)), "\n".join(lines)
        canvas.set_issues(marks)
        label.setText(text)
        label.setToolTip(tip)

    def check_playback(self) -> None:
        """재생을 시작할 때 샘플이 빠진 SFZ 트랙을 알린다. 읽는 일은 작업 스레드에서 하고 재생을 기다리게 하지 않는다."""
        s = self.w.session
        if s is None:
            return
        doc, todo = s.doc, {}
        for t in doc.tracks.values():
            inst = doc.instruments.get(t.instrument_id or "")
            if inst is not None and any(doc.notes_by_clip.get(c) for c in doc.clips_by_track.get(t.id, ())):
                p = resolve_instrument_path(inst, s.root, [Path(d) for d in self.ctx.settings.data.instrument_dirs])
                if p is not None and p.suffix.lower() in SFZ_EXT:
                    todo.setdefault(p, []).append(t.name)
        todo = {p: names for p, names in todo.items() if self._sfz_ok.get(p) != p.stat().st_mtime}
        if not todo:
            return

        def scan(tok, prog):
            bad = []
            for p, names in todo.items():
                tok.check()
                r = scan_file(p)
                if "library.warn.aiff" in r.warnings:      # TD-34: 파일은 있어도 sfizz가 소리를 내지 못한다
                    bad.append((", ".join(names), 0, ""))
                elif r.missing_samples:
                    bad.append((", ".join(names), len(r.missing_samples), r.missing_samples[0]))
                else:
                    self._sfz_ok[p] = p.stat().st_mtime
            return bad

        def done(h):
            if h.state == "done" and h.result:
                name, n, first = h.result[0]
                self.w.statusBar().showMessage(tr("library.playback_missing", track=name, count=n, first=first, more=len(h.result) - 1) if n
                                               else tr("library.playback_aiff", track=name), 12000)
        self.ctx.tasks.submit("task.library_scan", scan, on_done=done)

    def relink_project(self) -> int:
        """프로젝트에서 사라진 음원을 색인에 있는 같은 내용(SHA-256)의 파일로 잇는다. 내용이 다른 파일로는 바꾸지 않는다."""
        s = self.w.session
        if s is None:
            return 0
        fixed, left = 0, []
        for m in check_resources(s.doc, s.root, verify_hash=False):
            inst = s.doc.instruments.get(m.id) if m.kind == "instrument" else None
            found = self.index.find_by_hash(inst.sha256) if inst is not None and inst.sha256 else []
            if found and self.w.run_command(RelinkInstrument(inst.id, found[0], inst.sha256)):
                fixed += 1
            else:
                left.append(m.path)
        self._say("\n".join([tr("library.project_relinked", fixed=fixed, left=len(left)), *left[:5]]))
        return fixed

    # ------------------------------------------------------------ 미리 듣기
    def stop_preview(self) -> None:
        if self._preview is not None:
            self._preview.token.cancel()
            self._preview = None

    def preview(self, row: dict):
        svc = self.w.audio.service
        if svc is None:
            self._say(tr("library.preview_no_engine"))
            return None
        self.stop_preview()
        c = getattr(svc, "device_choice", None)
        dev = {"device_index": c.index, "null": c.null, "sample_rate": svc.device.sample_rate, "buffer": svc.device.buffer_frames} if c else {}
        def ok(r):
            if not r["silent"]:
                self.index.set_played(row["id"])
            self._say(tr("library.preview_silent" if r["silent"] else "library.preview_done"))
        self._preview = self._submit("library.previewing", lambda tok, prog: play_preview(self.w.audio.module, row, token=tok, **dev),
                                     ok)
        return self._preview
