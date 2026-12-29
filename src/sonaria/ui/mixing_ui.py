"""믹서 화면의 동작: 버스 추가, 캐비닛 응답 고르기, 프리즈, 마스터링."""
from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QMessageBox

from ..audio import compile as C
from ..audio import freeze as F
from ..audio import mastering as M
from ..audio.service import AudioDecodeError, load_audio_file
from ..commands.base import CompositeCommand
from ..commands.edits import AddTrack, SetEffectParam, SetMaster
from ..commands.mixing import SetEffectAsset, SetEffects, SetFreeze
from ..core.errors import SonariaError
from ..core.strings import has, tr
from ..model import fx_presets
from ..model.entities import Track, new_id
from .analysis_ui import copy_source
from .audio_ui import _EitherCancel


def why(key: str) -> str:
    return tr(key) if has(key) else key


class MixingController:
    def __init__(self, window):
        self.w = window
        self.dialog = None
        self.busy = None                       # 마스터 재기 작업
        self.freezing: dict[str, object] = {}  # 트랙 → 작업
        m, ch = window.mixer, window.mixer.channel
        ch.edit_requested.connect(self.w.run_command)
        ch.ir_requested.connect(self.pick_ir)
        ch.freeze_requested.connect(self.freeze)
        ch.unfreeze_requested.connect(lambda t: self.w.run_command(SetFreeze(t, None)))
        ch.ir_note, ch.freeze_state, ch.freezing = self.ir_note, self.freeze_state, lambda t: t in self.freezing
        m.add_bus.connect(self.add_bus)
        m.mastering_requested.connect(self.show_mastering)
        m.reset_requested.connect(lambda: self.w.audio.reset_meters())
        m.picked.connect(self._picked)

    @property
    def doc(self):
        return self.w.session.doc if self.w.session else None

    def _picked(self, tid: str) -> None:
        if tid and self.doc is not None and tid != self.w.sel_track:
            c = self.w.timeline.canvas
            c.sel_track, c.sel_clip = tid, None
            c.update()
            self.w.sel_clip = None
            self.w._on_track_selected(tid)

    def on_session(self) -> None:
        for h in [*self.freezing.values(), self.busy]:
            if h is not None:
                h.token.cancel()
        self.freezing, self.busy = {}, None
        if self.w.audio.service is not None:
            self.w.audio.service.master_ab = None
        self.w.audio.reset_meters()
        if self.dialog is not None:
            self.dialog.close()

    def _dirs(self) -> dict:
        sv = self.w.audio.service
        return {"search_dirs": sv.search_dirs, "profile_dirs": sv.profile_dirs} if sv else {}

    def _say(self, text: str) -> None:
        self.w.statusBar().showMessage(text, 8000)

    # ------------------------------------------------------------ 버스
    def add_bus(self, kind: str) -> None:
        d = self.doc
        if d is None:
            return
        n = 1 + sum(t.kind == kind for t in d.tracks.values())
        t = Track(id=new_id(), name=tr(f"mixer.{kind}_name", n=n), kind=kind)
        if self.w.run_command(AddTrack(t)):
            self.w.mixer.pick(t.id)

    # ------------------------------------------------------------ 캐비닛 응답
    def ir_note(self, tid: str, inst: str) -> str:
        d = self.doc
        fx = next((f for f in (d.master.insert_effects if not tid else d.mix[tid].insert_effects) if f.instance_id == inst), None)
        if fx is None or fx.asset_id is None:
            return tr("channel.ir_builtin", max=C.MAX_IR)
        name = Path(d.assets[fx.asset_id].path).name
        try:
            x = C.load_ir(d, self.w.session.root, fx.asset_id, d.timing.sample_rate)
        except AudioDecodeError as e:
            return tr("channel.ir_bad", name=name, why=why(e.key))
        return tr("channel.ir_info", name=name, n=len(x), max=C.MAX_IR)

    def pick_ir(self, tid: str, inst: str) -> None:
        path, _ = QFileDialog.getOpenFileName(self.w, tr("channel.ir"), self.w._default_dir(), tr("channel.ir_filter"))
        if path:
            self.set_ir(tid, inst, Path(path))

    def set_ir(self, tid: str, inst: str, path: Path, trim: bool | None = None) -> bool:
        """길이가 한도를 넘으면 자를지 묻는다. 자를 때는 자른 파일을 새로 만들어 무엇이 쓰이는지 남긴다."""
        import numpy as np
        import soundfile as sf

        s = self.w.session
        rate = int(s.doc.timing.sample_rate)
        try:
            info = sf.info(str(path))
            if info.duration > 60:
                raise AudioDecodeError("audio.problem.ir_too_long")
            x = load_audio_file(path, rate)
            if len(x) == 0 or not np.abs(x).max() > 1e-9:
                raise AudioDecodeError("audio.problem.ir_silent")
            if len(x) > C.MAX_IR:
                if trim is None:
                    trim = QMessageBox.question(self.w, tr("channel.ir_long_title"), tr("channel.ir_long", rate=rate, n=len(x), max=C.MAX_IR)) == QMessageBox.Yes
                if not trim:
                    return False
                x = x[:C.MAX_IR].copy()
                x[-256:] *= np.linspace(1, 0, 256, dtype=np.float32)[:, None]
                import tempfile

                with tempfile.TemporaryDirectory(prefix="sonaria-ir-") as d:
                    f = Path(d) / f"{path.stem}.wav"
                    sf.write(str(f), x, rate, subtype="FLOAT")
                    asset, _ = copy_source(f, s.root, lambda: None)
            else:
                asset, _ = copy_source(path, s.root, lambda: None)
        except (AudioDecodeError, SonariaError, OSError, RuntimeError) as e:
            QMessageBox.warning(self.w, tr("channel.ir"), tr("channel.ir_failed", why=why(getattr(e, "key", "") or type(e).__name__)))
            return False
        same = next((a for a in s.doc.assets.values() if a.sha256 == asset.sha256), None)
        return self.w.run_command(SetEffectAsset(tid or None, inst, same or asset))

    # ------------------------------------------------------------ 프리즈
    def freeze_state(self, tid: str) -> str:
        t = self.doc.tracks[tid]
        if t.freeze is None:
            return "none"
        sv = self.w.audio.service
        return (sv.freeze_states.get(tid) if sv else None) or "ok"

    def freeze(self, tid: str) -> None:
        if tid in self.freezing:
            self.freezing[tid].token.cancel()
            return
        s, a = self.w.session, self.w.audio
        if s is None or a.module is None:
            return
        snap, dirs = s.doc.snapshot(), self._dirs()

        def work(tok, prog):
            return F.render_freeze(a.module, snap, tid, s.root, cancel=_EitherCancel(threading.Event(), tok), progress=lambda v: prog(v, ""), **dirs)

        def done(h):
            if self.freezing.get(tid) is h:
                del self.freezing[tid]
            if self.w.session is not s:
                return
            if h.state == "failed":
                self._say(tr("channel.freeze_failed", why=type(h.exception).__name__))
            elif h.state != "done" or h.result[2].status == "cancelled":
                self._say(tr("channel.freeze_cancelled"))
            else:
                asset, key, r = h.result
                if asset is None:
                    self._say(tr("channel.freeze_failed", why=why(r.error_key or (r.problems[0][1] if r.problems else "render.warn.missing_samples"))))
                elif tid not in s.doc.tracks or F.freeze_key(s.doc.snapshot(), tid, s.root, dirs.get("search_dirs")) != key:
                    self._say(tr("channel.freeze_changed"))
                elif self.w.run_command(SetFreeze(tid, next((x for x in s.doc.assets.values() if x.sha256 == asset.sha256), asset), key)) and r.tail_hit_max:
                    self._say(tr("channel.freeze_tail"))
            self.w.mixer.refresh_channel()
        h = a.ctx.tasks.submit("task.freeze", work, on_done=done)
        if h is not None:
            self.freezing[tid] = h
        self.w.mixer.refresh_channel()

    # ------------------------------------------------------------ 마스터링
    def show_mastering(self) -> None:
        from .dialogs.mastering import MasteringDialog

        if self.doc is None:
            return
        if self.dialog is None:
            d = self.dialog = MasteringDialog(self.w)
            d.preset_requested.connect(self.apply_preset)
            d.auto_requested.connect(self.auto_gain)
            d.measure_requested.connect(self.measure)
            d.cancel_requested.connect(lambda: self.busy and self.busy.token.cancel())
            d.ab_requested.connect(self.set_ab)
            d.finished.connect(lambda _r: self.set_ab(False))     # 창을 닫으면 마스터를 다시 켠다
        self.dialog.show()
        self.dialog.raise_()

    def apply_preset(self, name: str) -> bool:
        ok = self.w.run_command(CompositeCommand([SetEffects(None, fx_presets.master_chain(name)), SetMaster(loudness_target_lufs=fx_presets.MASTERS[name][0])], "cmd.master_preset"))
        self.w.mixer.pick(self.w.mixer.MASTER)
        return ok

    def _job(self, fn, done) -> None:
        """곡 전체를 재는 일은 한 번에 하나만. 재는 동안 문서가 바뀌면 done이 받는 스냅샷 버전으로 알 수 있다."""
        s, a = self.w.session, self.w.audio
        if s is None or a.module is None or self.busy is not None:
            return
        snap, dirs, dlg = s.doc.snapshot(), self._dirs(), self.dialog
        dlg.set_busy(True)

        def work(tok, prog):
            c = _EitherCancel(threading.Event(), tok)
            return fn(snap, dict(cancel=c, progress=lambda v: prog(v, ""), **dirs))

        def finish(h):
            if self.busy is h:
                self.busy = None
            if self.w.session is not s:
                return
            dlg.set_busy(False)
            err = h.exception
            if h.state != "done":
                dlg.text.setText(tr("mastering.failed", why=why(str(err)) if isinstance(err, M.MeasureFailed) else type(err).__name__ if err else tr("mastering.cancel")))
            done(h.result if h.state == "done" else None, snap)
        self.busy = a.ctx.tasks.submit("task.mastering", work, on_done=finish)

    def _show(self, m: M.Measure, doc) -> None:
        f = lambda v: "-" if v is None else f"{v:.1f}"  # noqa: E731
        lim = [x.params.get("ceiling_db", -1.0) for x in doc.master.insert_effects if x.type_id == "builtin.limiter" and x.enabled]
        self.dialog.text.setText(tr("mastering.result", i=f(m.integrated), target=f(doc.master.loudness_target_lufs), s=f(m.short), tp=f(m.true_peak_db), gr=f(m.reduction_db)))
        ws = M.warnings(m, doc.master.loudness_target_lufs, lim[-1] if lim else None)
        self.dialog.warn.setText("\n".join(tr(k, **p) for k, p in ws) or tr("mastering.ok"))

    def measure(self) -> None:
        root, module = self.w.session.root, self.w.audio.module
        self._job(lambda snap, kw: M.measure(module, snap, root, **kw), lambda m, snap: m and self._show(m, snap))

    def auto_gain(self, keep: bool) -> None:
        if not M.can_auto(self.doc):
            self.dialog.text.setText(tr("mastering.no_gain"))
            return
        root, module = self.w.session.root, self.w.audio.module

        def done(r, snap):
            if r is None:
                return
            gain, m = r
            fx = self.doc.master.insert_effects
            if m.integrated is not None and fx and fx[0].instance_id == snap.master.insert_effects[0].instance_id:
                self.w.run_command(SetEffectParam(None, fx[0].instance_id, "gain_db", gain))
            self._show(m, snap)
            self.dialog.text.setText(self.dialog.text.text() + "\n" + tr("mastering.gain", db=f"{gain:+.1f}"))
        self._job(lambda snap, kw: M.auto_gain(module, snap, root, keep_dynamics=keep, **kw), done)

    def set_ab(self, on: bool) -> None:
        sv = self.w.audio.service
        if sv is None or self.w.session is None:
            return

        def put(v):
            sv.master_ab = v
            sv.apply_mix(self.doc)
        if not on:
            if sv.master_ab is not None:
                put(None)
            if self.dialog is not None:
                self.dialog.ab.setChecked(False)
            return
        root, module = self.w.session.root, self.w.audio.module

        def work(snap, kw):
            out = []
            for v in (snap, M.bypassed(snap)):
                try:
                    out.append(M.measure(module, v, root, **kw).integrated)
                except M.MeasureFailed as e:
                    if str(e) == "cancelled":
                        raise
                    out.append(None)
            return out

        def done(r, _snap):
            if r is None:
                self.dialog.ab.setChecked(False)
                return
            ok = None not in r
            d = max(-40.0, min(24.0, r[0] - r[1])) if ok else 0.0
            put(d)
            self.dialog.ab.setChecked(True)
            self.dialog.text.setText(tr("mastering.ab_matched", db=f"{d:+.1f}") if ok else tr("mastering.ab_unmatched"))
        self._job(work, done)
