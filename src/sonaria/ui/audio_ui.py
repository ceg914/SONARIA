"""GUI와 재생 서비스 연결: 트랜스포트, 재생 헤드, 미터, 믹서, 가상 건반, 음 미리 듣기, 장치 설정, 렌더.

- 서비스 알림(제어·감시 스레드)은 Qt 신호(대기열 연결)로 GUI 스레드에 넘긴다.
- 편집이 끝나면 40 ms 뒤 한 번 스냅샷을 만들어 서비스에 넘긴다(연속 편집은 한 번에 반영).
- 화면 갱신(재생 헤드·위치·미터)은 30 Hz 타이머로 엔진의 원자 값을 읽는다(잠금 없음).
"""
from __future__ import annotations

import logging
import os
import threading
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal, Slot

from ..audio.loudness import LoudnessMeter
from ..audio.loudness import db as lin_db
from ..audio import devices as D
from ..audio.render import RenderSettings, render_project
from ..audio.service import AudioEngineService, DeviceSettings, ServiceEvent
from ..commands.edits import SetChannelStrip, SetLoop
from ..core.strings import tr
from ..model.entities import LoopRange
from ..model.timebase import format_bbt

log = logging.getLogger("sonaria.ui.audio")
PREVIEW_MS = 300.0


def render_message(r, sample_rate: int) -> tuple[str, bool]:
    """내보내기 결과를 알리는 문구와 성공 여부. 경고는 종류마다 따로 적는다."""
    if r.status == "cancelled":
        return tr("render.result.cancelled"), False
    if r.status not in ("done", "done_with_warnings"):
        return tr("render.result.failed", reason=tr(r.error_key, detail=r.error_detail)), False
    lines = [tr("render.result.done", files=len(r.files), path=str(r.files[0]), peak=f"{r.peak_dbfs:.1f}",
                seconds=f"{r.frames / max(1, sample_rate):.1f}")]
    names = ", ".join(f"{name}({n}, {file})" for _, name, n, file in r.missing_samples[:3])
    values = {"render.warn.clipped": r.clipped_samples, "render.warn.problems": len(r.problems),
              "render.warn.missing_samples": len(r.missing_samples)}
    lines += [tr(key, count=values.get(key, 0), names=names) for key in r.warnings]
    if r.tail_hit_max:
        lines.append(tr("render.warn.tail_max"))
    return "\n".join(lines), True


class _EitherCancel:
    """내보내기 취소: 대화 상자의 취소 또는 작업 관리자의 취소(앱 종료)."""

    def __init__(self, event: threading.Event, token):
        self._event, self._token = event, token

    def is_set(self) -> bool:
        return self._event.is_set() or self._token.cancelled


class AudioController(QObject):
    service_event = Signal(object)
    render_progress = Signal(float)

    def __init__(self, window):
        super().__init__(window)
        self.w = window
        self.loudness, self._ticks, self._rms, self._rms_master = LoudnessMeter(), 0, {}, 0.0
        self.ctx = window.ctx
        self.service: AudioEngineService | None = None
        self.module = None
        self.branch = None
        self.loop_enabled = False
        self.service_event.connect(self._on_event)
        self.ui_timer = QTimer(self)
        self.ui_timer.setInterval(33)
        self.ui_timer.timeout.connect(self._tick)
        self.sync_timer = QTimer(self)
        self.sync_timer.setSingleShot(True)
        self.sync_timer.setInterval(40)
        self.sync_timer.timeout.connect(self._push_update)
        self.status_timer = QTimer(self)
        self.status_timer.setInterval(500)
        self.status_timer.timeout.connect(self._status)
        self.render_dialog = None
        self.settings_dialog = None
        self.last_event: ServiceEvent | None = None
        self.last_sync: dict = {}
        self.render_result = None
        self._render_sr = 48000
        self._cs = None
        self._cs_full = False
        self._shown_tick = None

    # ------------------------------------------------------------ 연결
    @property
    def active(self) -> bool:
        return self.service is not None

    def attach(self, module) -> None:
        if self.service is not None or module is None:
            return
        s = self.ctx.settings.data
        dirs = list(s.instrument_dirs)
        from ..audio.compile import library_search_dirs

        profile_dirs = [self.ctx.paths.data / "latency_profiles"]
        repo_prof = Path(__file__).resolve().parents[3] / "artifacts" / "step0" / "latency"
        if repo_prof.is_dir():
            profile_dirs.append(repo_prof)
        try:
            self.service = AudioEngineService(module, sample_rate=int(s.audio_sample_rate),
                                              search_dirs=library_search_dirs(dirs), profile_dirs=profile_dirs,
                                              notify=self.service_event.emit)
        except Exception as ex:  # noqa: BLE001
            log.warning(tr("log.audio_start_failed", detail=repr(ex)))
            self.w.statusBar().showMessage(tr("audio.error.start", detail=type(ex).__name__), 8000)
            return
        self.module = module
        self.service.metronome = bool(s.metronome)
        self.service.count_in_bars = int(s.count_in_bars)
        self.open_device(self.saved_device())
        if self.w.session is not None:
            self.on_session(self.w.session)
        self.ui_timer.start()
        self.status_timer.start()
        self.w.update_audio_actions()

    def saved_device(self) -> DeviceSettings:
        s = self.ctx.settings.data
        name = os.environ.get("SONARIA_AUDIO_DEVICE", s.audio_device)  # 시험·CI: "null"이면 가상 장치
        return DeviceSettings(s.audio_host_api, name, int(s.audio_sample_rate), int(s.audio_buffer))

    def open_device(self, settings: DeviceSettings):
        fut = self.service.open_device(settings)

        def done(f):
            ex = f.exception()
            if ex is not None:
                self.service_event.emit(ServiceEvent("error", "audio.error.device_open", {"exc": ex}))
        fut.add_done_callback(done)
        return fut

    def on_session(self, session) -> None:
        if self.service is None:
            return
        if session is None:
            self.service.close_project()
            self.loop_enabled = False
            return
        self.loop_enabled = False
        self.branch = None
        self._shown_tick = None
        self.service.set_loop(0, 0, False)
        self.service.load_project(session.doc.snapshot(), session.root)
        self.service.play_start_tick = 0

    def doc_changed(self, cs=None) -> None:
        if self.service is not None and self.w.session is not None:
            if cs is None:
                self._cs_full = True
            elif not self._cs_full:
                from ..model.document import ChangeSet

                if self._cs is None:
                    self._cs = ChangeSet()
                self._cs.merge(cs)
            self.sync_timer.start()

    def set_branch(self, snap) -> None:
        """AI 제안을 적용한 스냅샷을 원본 대신 들려준다. None이면 원본. 내보내기는 늘 원본을 쓴다."""
        self.branch = snap
        self._cs_full = True
        self._push_update()

    @Slot()
    def _push_update(self) -> None:
        if self.branch is not None and self.service is not None and self.w.session is not None:
            self._cs, self._cs_full = None, True          # 원본으로 돌아올 때 전체를 다시 넘긴다
            self.service.update(self.branch, None, None)
            return
        cs, self._cs = (None if self._cs_full else self._cs), None
        self._cs_full = False
        if self.service is None or self.w.session is None:
            return
        doc = self.w.session.doc
        clip_notes = None
        if cs is not None and not (cs.timing or cs.tracks or cs.other):
            # 바뀐 클립의 음표 ID만 넘긴다(서비스가 10만 음표 전체 색인을 만들지 않게)
            dirty = set(cs.clips)
            for nid in cs.notes:
                n = doc.notes.get(nid)
                if n is not None:
                    dirty.add(n.clip_id)
            clip_notes = {cid: list(doc.notes_by_clip.get(cid, ())) for cid in dirty}
        self.service.update(doc.snapshot(), cs, clip_notes)

    # ------------------------------------------------------------ 트랜스포트
    def play_pause(self) -> None:
        if self.service is None or self.w.session is None:
            return
        if self.service.is_playing() and self.service.play_requested():
            self.service.pause()
        else:
            self.service.play()
            self.w.library_ui.check_playback()

    def stop(self) -> None:
        if self.service is not None:
            self.service.stop()

    def rewind(self) -> None:
        if self.service is not None:
            self.service.seek_tick(0)

    def seek(self, tick: int) -> None:
        if self.service is not None:
            self.service.seek_tick(int(tick))

    def panic(self) -> None:
        if self.service is not None:
            self.service.panic()
            self.w.keyboard.keys.release_all()

    def set_metronome(self, on: bool) -> None:
        self.ctx.settings.update(metronome=bool(on))
        if self.service is not None:
            self.service.set_metronome(bool(on))

    def set_count_in(self, bars: int) -> None:
        self.ctx.settings.update(count_in_bars=int(bars))
        if self.service is not None:
            self.service.count_in_bars = int(bars)

    def set_loop(self, on: bool) -> None:
        s = self.w.session
        if self.service is None or s is None:
            return
        doc = s.doc
        if on and doc.loop is None:
            c = doc.clips.get(self.w.sel_clip) if self.w.sel_clip else None
            loop = LoopRange(start_tick=c.start_tick, end_tick=c.start_tick + c.length_tick) if c else \
                LoopRange(start_tick=0, end_tick=doc.meter_map.bar_start_tick(5))
            self.w.run_command(SetLoop(loop))
        self.loop_enabled = bool(on) and doc.loop is not None
        if doc.loop is not None:
            self.service.set_loop(doc.loop.start_tick, doc.loop.end_tick, self.loop_enabled)
        self.w.timeline.canvas.set_loop(doc.loop, self.loop_enabled)

    # ------------------------------------------------------------ 연주·미리 듣기
    def preview(self, track_id: str | None, pitch: int, velocity: int) -> None:
        if self.service is None or track_id is None:
            return
        if not self.service.live_note(track_id, pitch, velocity, True, PREVIEW_MS):
            self.w.statusBar().showMessage(tr("audio.notice.loading_instrument"), 2000)

    def reset_meters(self) -> None:
        self.loudness.reset()
        self.w.mixer.set_loudness(None, None, None, None)

    def keyboard_note(self, pitch: int, velocity: int, on: bool) -> None:
        tid = self.w.sel_track
        if self.service is None or tid is None:
            return
        ok = self.service.live_note(tid, pitch, velocity, on)
        if on and not ok:
            self.w.statusBar().showMessage(tr("audio.notice.loading_instrument"), 2000)

    # ------------------------------------------------------------ 믹서
    def mixer_changed(self, tid: str, field: str, value, commit: bool) -> None:
        s = self.w.session
        if s is None:
            return
        if tid == "":  # 마스터
            if commit:
                from ..commands.edits import SetMaster

                self.w.run_command(SetMaster(gain_db=float(value)))
            elif self.service is not None:
                with self.service.using_engine() as e:
                    e.set_master_gain_db(float(value))
            return
        if not commit:
            eid = self.service.track_index.get(tid) if self.service else None
            if eid is not None:
                with self.service.using_engine() as e:
                    if field == "gain_db":
                        e.set_track_gain_db(eid, float(value))
                    elif field == "pan":
                        e.set_track_pan(eid, float(value))
            return
        cur = s.doc.mix.get(tid)
        if cur is not None and getattr(cur, field) == value:
            return
        if self.w.run_command(SetChannelStrip(tid, **{field: value})) and self.service is not None:
            self.service.apply_mix(s.doc)

    # ------------------------------------------------------------ 화면 갱신
    @Slot()
    def _tick(self) -> None:
        sv, s = self.service, self.w.session
        if sv is None or s is None:
            self.w.timeline.canvas.set_playhead(None)
            self.w.piano.canvas.set_playhead(None)
            return
        tick = sv.position_tick()
        if tick != self._shown_tick:  # 값이 바뀔 때만 글자를 바꾼다(Qt 호출 줄이기)
            self._shown_tick = tick
            if tick < 0:
                self.w.pos_label.setText(tr("transport.count_in_running"))
                self.w.time_label.setText("")
            else:
                doc = s.doc
                self.w.pos_label.setText(format_bbt(doc.meter_map, tick))
                sec = doc.tempo_map.tick_to_seconds(tick)
                self.w.time_label.setText(f"{int(sec // 60):02d}:{sec % 60:06.3f}")
        shown = max(0, tick)
        self.w.timeline.canvas.set_playhead(shown)
        self.w.piano.canvas.set_playhead(shown)
        lv = sv.meters()
        self.loudness.add(lv["loudness_blocks"], lv["true_peak"])
        self._ticks += 1
        slow = self._ticks % 6 == 0                      # 글자는 초당 다섯 번이면 읽기에 충분하다
        self._rms = {t: max(v, self._rms.get(t, 0.0)) for t, v in lv["rms"].items()}
        self._rms_master = max(self._rms_master, lv["master_rms"])
        self.w.mixer.set_levels({**lv, "rms": self._rms, "master_rms": self._rms_master}, sv.reductions() if slow else None)
        if slow:
            self._rms, self._rms_master = {}, 0.0
            m = self.loudness
            self.w.mixer.set_loudness(m.momentary(), m.short_term(), m.integrated(), lin_db(m.max_true_peak))
        playing = sv.is_playing()
        a = self.w.actions_["transport.play"]
        want = tr("action.transport.pause") if playing else tr("action.transport.play")
        if a.text() != want:
            a.setText(want)

    @Slot()
    def _status(self) -> None:
        sv = self.service
        if sv is None:
            return
        st = sv.stats()
        dev = st.get("device")
        if dev:
            self.w.lbl_device.setText(tr("status.device", name=dev.get("device_name", ""), rate=int(dev.get("actual_sample_rate", 0)),
                                         buffer=int(dev.get("requested_frames", 0))))
            self.w.lbl_device.setToolTip(tr("status.device_tip", host=D.host_label(dev),
                                            latency=f"{1000.0 * dev.get('reported_output_latency', 0.0):.1f}"))
            load = dev.get("cpu_load", -1.0)
            self.w.lbl_buffer.setText(tr("status.perf", load=(f"{100.0 * load:.0f}%" if load >= 0 else "-"),
                                         underruns=int(dev.get("underflow_flags", 0)), misses=int(dev.get("deadline_misses", 0)),
                                         drops=int(st["engine"].get("track_blocks_dropped", 0))))
        else:
            self.w.lbl_device.setText(tr("status.device_none"))
            self.w.lbl_buffer.setText(tr("status.buffer_none"))

    # ------------------------------------------------------------ 서비스 알림(GUI 스레드)
    @Slot(object)
    def _on_event(self, ev: ServiceEvent) -> None:
        self.last_event = ev
        sb = self.w.statusBar()
        if ev.kind == "synced":
            self.last_sync = ev.params
            self.w.mixer.refresh_channel()             # 프리즈가 살아 있는지 표시를 맞춘다
            probs = ev.params.get("problems") or []
            if probs:
                tid, key, detail = probs[0]
                name = ""
                s = self.w.session
                if s is not None and tid in s.doc.tracks:
                    name = s.doc.tracks[tid].name
                sb.showMessage(tr("audio.notice.track_problem", track=name or "-", reason=tr(key, detail=detail),
                                  count=len(probs)), 8000)
        elif ev.kind == "device_opened":
            if ev.key:
                sb.showMessage(tr(ev.key), 8000)
            if self.settings_dialog is not None:
                self.settings_dialog.set_actual(self.service.stats().get("device"))
        elif ev.kind in ("device_lost", "device_recovered", "device_failed"):
            sb.showMessage(tr(ev.key, **{k: v for k, v in ev.params.items() if isinstance(v, (str, int, float))}), 8000)
        elif ev.kind == "error":
            exc = ev.params.get("exc")
            from ..audio.devices import SettingsRejected

            if isinstance(exc, SettingsRejected):
                text = tr(exc.key, **exc.params)
            else:
                text = tr(ev.key, detail=str(exc)[:160])
            sb.showMessage(text, 10000)
            if self.settings_dialog is not None:
                self.settings_dialog.show_error(text)

    # ------------------------------------------------------------ 대화 상자
    def show_settings(self) -> None:
        from .dialogs.audio import AudioSettingsDialog

        if self.service is None:
            return
        try:
            devices, apis = self.service.list_devices()
        except Exception:  # noqa: BLE001
            devices, apis = [], []

        def probe(host, name, frames):
            if not name:
                choice = D.choose_default(devices, apis)
            else:
                choice = D.find_saved(devices, host, name)
            if choice is None:
                return []
            return self.service.probe(choice.index, frames)

        cur = self.service.device or self.saved_device()
        dlg = AudioSettingsDialog(devices, probe, cur, self.service.stats().get("device"), self.w)
        self.settings_dialog = dlg

        def apply(settings):
            try:
                D.validate(settings.sample_rate, settings.buffer_frames)
            except D.SettingsRejected as ex:
                dlg.show_error(tr(ex.key, **ex.params))
                return
            self.ctx.settings.update(audio_host_api=settings.host_api, audio_device=settings.device_name,
                                     audio_sample_rate=settings.sample_rate, audio_buffer=settings.buffer_frames)
            self.open_device(settings)
        dlg.apply_requested.connect(apply)
        dlg.finished.connect(lambda _r: setattr(self, "settings_dialog", None))
        dlg.open()

    def show_effect_chain(self) -> None:
        """트랙·마스터 인서트 이펙터 체인 진단 대화 상자(STEP 2 ADDENDUM, 구조 검증용)."""
        from ..audio.effects import default_params
        from ..commands.edits import AddEffect, RemoveEffect, ReorderEffect, SetEffectEnabled, SetEffectParam
        from ..model.entities import EffectInstance, new_id
        from .dialogs.effects import MASTER, EffectChainDialog

        s = self.w.session
        if s is None:
            return
        names = {tid: s.doc.tracks[tid].name for tid in s.doc.track_order if tid in s.doc.tracks}
        dlg = EffectChainDialog(names, self.w)

        def owner_effects(track_id: str):
            doc = self.w.session.doc
            owner = doc.master if track_id == MASTER else doc.mix.get(track_id)
            return owner.insert_effects if owner is not None else ()

        def refresh(track_id: str) -> None:
            dlg.set_chain([{"instance_id": fx.instance_id, "type_id": fx.type_id, "enabled": fx.enabled,
                           "params": dict(fx.params)} for fx in owner_effects(track_id)])

        def apply_cmd(cmd) -> None:
            if self.w.run_command(cmd) and self.service is not None:
                self.service.apply_mix(self.w.session.doc)

        def on_add(track_id: str, type_id: str) -> None:
            tid = None if track_id == MASTER else track_id
            fx = EffectInstance(instance_id=new_id(), type_id=type_id, enabled=True, params=default_params(type_id))
            apply_cmd(AddEffect(tid, fx))
            refresh(track_id)

        def on_remove(track_id: str, instance_id: str) -> None:
            apply_cmd(RemoveEffect(None if track_id == MASTER else track_id, instance_id))
            refresh(track_id)

        def on_reorder(track_id: str, instance_id: str, new_index: int) -> None:
            apply_cmd(ReorderEffect(None if track_id == MASTER else track_id, instance_id, new_index))
            refresh(track_id)

        def on_param(track_id: str, instance_id: str, name: str, value: float) -> None:
            apply_cmd(SetEffectParam(None if track_id == MASTER else track_id, instance_id, name, value))

        def on_enabled(track_id: str, instance_id: str, enabled: bool) -> None:
            apply_cmd(SetEffectEnabled(None if track_id == MASTER else track_id, instance_id, enabled))
            refresh(track_id)

        dlg.target_changed.connect(refresh)
        dlg.add_requested.connect(on_add)
        dlg.remove_requested.connect(on_remove)
        dlg.reorder_requested.connect(on_reorder)
        dlg.param_requested.connect(on_param)
        dlg.enabled_requested.connect(on_enabled)
        refresh(dlg.current_target())
        dlg.open()

    def export_audio(self) -> None:
        from .dialogs.audio import RenderDialog

        s = self.w.session
        if s is None or self.module is None:
            return
        base = Path(self.ctx.settings.data.last_render_dir or (s.root.parent if s.root else Path.home()))
        name = "".join(ch for ch in s.doc.info.name if ch not in '\\/:*?"<>|') or "render"
        dlg = RenderDialog(base / f"{name}.wav", self.w.sel_clip is not None, s.doc.loop is not None,
                           self.ctx.settings.data.export_quality, self.w)
        self.render_dialog = dlg
        self.render_progress.connect(dlg.set_progress)

        def start(rs: RenderSettings):
            snap = s.doc.snapshot()
            if rs.range == "selection" and self.w.sel_clip in s.doc.clips:
                c = s.doc.clips[self.w.sel_clip]
                rs.start_tick, rs.end_tick = c.start_tick, c.start_tick + c.length_tick
            rs.sample_rate = int(snap.timing.sample_rate)
            self._render_sr = rs.sample_rate
            self.ctx.settings.update(last_render_dir=str(Path(rs.path).parent))
            svc = self.service
            search = svc.search_dirs if svc else None
            prof = svc.profile_dirs if svc else None

            def work(token, progress):
                return render_project(self.module, snap, s.root, rs, progress=self.render_progress.emit,
                                      cancel=_EitherCancel(dlg.cancel_event, token), search_dirs=search, profile_dirs=prof)
            self.ctx.tasks.submit("task.render", work, on_done=lambda h: self._render_done(dlg, h))
        dlg.start_requested.connect(start)
        dlg.finished.connect(lambda _r: dlg.cancel_event.set())
        dlg.open()

    def _render_done(self, dlg, h) -> None:
        r = h.result if h.state == "done" else None
        self.render_result = r
        if r is None:
            dlg.finished_with(tr("render.result.failed", reason=type(h.exception).__name__ if h.exception else "-"), False)
            return
        dlg.finished_with(*render_message(r, self._render_sr))

    def shutdown(self) -> None:
        self.ui_timer.stop()
        self.status_timer.stop()
        self.sync_timer.stop()
        if self.service is not None:
            self.service.shutdown()  # 실패하면 서비스가 로그에 남긴다
            self.service = None
