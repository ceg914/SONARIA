"""AI Studio의 진행. 통신은 작업 스레드에서, 문서 변경은 GUI 스레드에서 명령으로 한다. 보내기를 누르기 전에는 아무 데도 접속하지 않는다."""
from __future__ import annotations

import dataclasses
import tempfile
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from ..ai import providers, transport
from ..ai.check import Checked, check
from ..ai.context import Context, Target, build_context, is_stale, system_prompt, user_message
from ..ai.keys import KeyStore
from ..ai.proposals import Proposal, ProposalStore, applied_ids
from ..ai.schema import parse_suggestion
from ..commands.edits import SetMemory
from ..core.errors import SonariaError, ValidationFailed
from ..core.strings import tr


class AIController(QObject):
    text_arrived = Signal(int, str)     # 작업 스레드에서 보낸 글을 GUI 스레드로 옮긴다

    def __init__(self, window):
        super().__init__(window)
        self.w = window
        self.keys = KeyStore()
        self.endpoints = dict(providers.ENDPOINTS)   # 시험에서 이 컴퓨터의 모의 서버로 바꾼다
        self.limits = transport.Limits()
        self.dialog = None
        self.task = None
        self.proposals: list[Proposal] = []
        self.branch: str | None = None               # 지금 들려주는 제안(B). None이면 원본(A)
        self._run = 0
        self.text_arrived.connect(self._on_text)

    @property
    def doc(self):
        return self.w.session.doc if self.w.session else None

    @property
    def store(self) -> ProposalStore:
        return ProposalStore(self.w.session.root)

    # ------------------------------------------------------------ 화면
    def show(self) -> None:
        from .dialogs.ai import AIDialog

        if self.w.session is None:
            return
        if self.dialog is None:
            self.proposals = self.store.load()
            self.dialog = AIDialog(self, self.w)
        self.dialog.take_selection()
        self.dialog.show()
        self.dialog.raise_()

    def on_session(self) -> None:
        self.cancel()
        self.task = None
        self._run += 1                               # 앞 프로젝트에서 보낸 요청의 답은 버린다
        self.branch, self.proposals = None, []
        if self.dialog is not None:
            self.dialog.close()
            self.dialog.deleteLater()
            self.dialog = None

    def on_doc_changed(self) -> None:
        self.listen(None)
        if self.dialog is not None and self.dialog.isVisible():
            self.dialog.refresh()

    # ------------------------------------------------------------ 요청
    def support(self, track_id: str) -> dict | None:
        """배정한 음원이 낼 수 있는 음과 주법. 라이브러리에 읽은 기록이 없으면 None(모름)."""
        inst = self.doc.instruments.get(self.doc.tracks[track_id].instrument_id or "")
        if inst is None:
            return None
        if inst.engine == "synth":
            return {"key_low": 0, "key_high": 127, "articulations": [], "switch_keys": []}
        caps = next((r["caps"] for r in self.w.library_ui.index.search(engine=inst.engine)
                     if r["sha256"] == inst.sha256 and (r["bank"], r["program"]) == (inst.bank, inst.program)), None)
        if caps is None:
            return None
        sw = list(caps.get("keyswitches", ()))
        return {"key_low": caps.get("key_low"), "key_high": caps.get("key_high"), "articulations": [n for _, n in sw if n], "switch_keys": [k for k, _ in sw]}

    def prepare(self, target: Target) -> tuple[Context, str]:
        ctx = build_context(self.doc, target, self.support)
        return ctx, user_message(self.doc, ctx)

    def send(self, provider: str, model: str, target: Target) -> bool:
        if self.task is not None and self.task.active:
            return False
        try:
            key = self.keys.get(provider)
            if not key:
                raise SonariaError("error.ai.no_key", provider=providers.LABELS[provider])
            ctx, message = self.prepare(target)
            req = providers.build_request(provider, model, key, system_prompt(target.mode), message, target.mode)
        except SonariaError as e:
            self._say(e.message, True)
            return False
        self._run += 1
        run, s, base, limits = self._run, self.w.session, self.endpoints[provider], self.limits

        def work(tok, prog):
            return transport.stream(base, provider, req, tok, lambda t: self.text_arrived.emit(run, t), limits)

        def done(h):
            if self.task is h:
                self.task = None
            if run != self._run or self.w.session is not s:
                return
            if self.dialog is not None:
                self.dialog.set_running(False)
            if h.state != "done":
                self._say(tr("ai.cancelled") if h.state == "cancelled" else self._reason(h.exception), h.state != "cancelled")
                return
            self._received(provider, model, ctx, h.result)
        self.task = self.w.ctx.tasks.submit("task.ai", work, on_done=done)
        if self.dialog is not None:
            self.dialog.set_running(True)
        return True

    @staticmethod
    def _reason(e) -> str:
        return e.message if isinstance(e, SonariaError) else tr("error.ai.failed", reason=type(e).__name__)

    def _on_text(self, run: int, text: str) -> None:
        if run == self._run and self.dialog is not None and self.task is not None and not self.task.token.cancelled:
            self.dialog.add_text(text)

    def _received(self, provider: str, model: str, ctx: Context, r: providers.Reply) -> None:
        """받은 응답을 검증해 제안으로 남긴다. 어긋난 응답은 이유만 알리고 버린다. 여기서는 문서를 바꾸지 않는다."""
        usage = tr("ai.usage", input=r.usage.get("input", "?"), output=r.usage.get("output", "?"))
        try:
            if r.refusal is not None:
                raise SonariaError("error.ai.refused", reason=r.refusal[:300] or "-")
            if not r.complete:
                raise SonariaError("error.ai.incomplete", reason=r.stop[:40])
            p = Proposal(provider, model, ctx, None if ctx.target.mode == "teacher" else parse_suggestion(r.text), r.text if ctx.target.mode == "teacher" else "", r.usage)
            if p.suggestion is not None:
                stale = is_stale(self.doc, ctx)
                if not stale and p.suggestion.operations:
                    check(self.doc, ctx, p.suggestion, p.id)
        except SonariaError as e:
            lines = e.messages()[:5] if isinstance(e, ValidationFailed) else [e.message]
            self._say(tr("ai.rejected_reply", reason="\n".join(lines)) + "\n" + usage, True)
            return
        try:
            self.store.save(p)
        except OSError as e:
            self._say(tr("error.ai.save", reason=type(e).__name__), True)
        self.proposals.insert(0, p)
        self._say(tr("ai.received", count=len(p.suggestion.operations) if p.suggestion else 0) + " " + usage)
        if self.dialog is not None:
            self.dialog.show_proposal(p)

    def cancel(self) -> None:
        if self.task is not None:
            self.task.token.cancel()

    def list_models(self, provider: str) -> bool:
        key = self.keys.get(provider)
        if not key:
            self._say(tr("error.ai.no_key", provider=providers.LABELS[provider]), True)
            return False
        base = self.endpoints[provider]

        def done(h):
            if self.dialog is None:
                return
            if h.state == "done":
                self.dialog.set_models(provider, h.result)
            elif h.state == "failed":
                self._say(self._reason(h.exception), True)
        self.w.ctx.tasks.submit("task.ai_models", lambda tok, prog: transport.fetch_models(base, provider, providers.models_request(provider, key), tok), on_done=done)
        return True

    def _say(self, text: str, warn: bool = False) -> None:
        if self.dialog is not None:
            self.dialog.say(text, warn)
        self.w.statusBar().showMessage(text.splitlines()[0], 8000)

    # ------------------------------------------------------------ 제안
    def checked(self, p: Proposal, chosen: set[int] | None = None, recheck: bool = False) -> Checked:
        return check(self.doc, p.context, p.suggestion, p.id, chosen, recheck)

    def applied(self) -> set[str]:
        s = self.w.session
        return applied_ids(s.history.entries, s.edit_log.read(5000))

    def state(self, p: Proposal, applied: set[str] | None = None, look: bool = True) -> str:
        """look=False면 오래됐는지는 보지 않는다(목록의 제안마다 음표를 견주면 편집이 느려진다)."""
        if p.suggestion is None:
            return "text"
        if p.id in (self.applied() if applied is None else applied):
            return "applied"
        return "rejected" if p.state == "rejected" else "stale" if look and is_stale(self.doc, p.context) else "open"

    def apply(self, p: Proposal, chosen: set[int], recheck: bool = False) -> bool:
        """다시 검증한 뒤 한 단계로 적용한다. 프로젝트가 그사이 바뀌었으면 거부한다."""
        self.listen(None)
        if p.id in self.applied():
            self._say(tr("ai.already"), True)
            return False
        try:
            c = self.checked(p, chosen, recheck)
        except ValidationFailed as e:
            self._say("\n".join(e.messages()[:5]), True)
            return False
        if self.w.run_command(c.command):
            self._say(tr("ai.applied", count=len(c.changes)))
            return True
        return False

    def reject(self, p: Proposal) -> None:
        self.listen(None)
        p.state = "rejected"
        try:
            self.store.save(p)
        except OSError as e:
            self._say(tr("error.ai.save", reason=type(e).__name__), True)
        if self.dialog is not None:
            self.dialog.refresh()

    def delete(self, p: Proposal) -> None:
        self.listen(None)
        self.store.delete(p)
        self.proposals.remove(p)
        if self.dialog is not None:
            self.dialog.refresh()

    # ------------------------------------------------------------ A/B
    def listen(self, p: Proposal | None, chosen: set[int] | None = None, recheck: bool = False, trim_db: float = 0.0) -> bool:
        """재생 엔진에 제안을 적용한 모습을 넘긴다(B). None이면 원본(A)으로 돌아온다. 프로젝트 문서는 어느 쪽이든 그대로다."""
        if p is None:
            if self.branch is not None:
                self.branch = None
                self.w.audio.set_branch(None)
                if self.dialog is not None:
                    self.dialog.show_ab()
            return True
        try:
            snap = self.checked(p, chosen, recheck).branch
        except ValidationFailed as e:
            self._say("\n".join(e.messages()[:3]), True)
            return False
        if trim_db:
            m = snap.master
            snap = dataclasses.replace(snap, master=m.model_copy(update={"gain_db": max(-24.0, min(12.0, m.gain_db + trim_db))}))
        self.branch = p.id
        self.w.audio.set_branch(snap)
        if self.dialog is not None:
            self.dialog.show_ab()
        return True

    def match_loudness(self, p: Proposal, chosen: set[int], recheck: bool, put) -> bool:
        """두 쪽을 같은 구간으로 렌더해 통합 음량 차이를 잰다. put(A LUFS, B LUFS). 잴 수 없으면 None이 들어간다."""
        a = self.w.audio
        if a.module is None:
            self._say(tr("ai.no_engine"), True)
            return False
        try:
            snaps = (self.doc.snapshot(), self.checked(p, chosen, recheck).branch)
        except ValidationFailed as e:
            self._say("\n".join(e.messages()[:3]), True)
            return False
        t, root, svc, module = p.context.target, self.w.session.root, a.service, a.module
        dirs = {"search_dirs": svc.search_dirs, "profile_dirs": svc.profile_dirs} if svc else {}

        def work(tok, prog):
            import soundfile as sf

            from ..analysis.dsp import loudness
            from ..audio.render import RenderSettings, render_project
            from .audio_ui import _EitherCancel
            import threading

            out = []
            with tempfile.TemporaryDirectory(prefix="sonaria-ab-") as d:
                for i, snap in enumerate(snaps):
                    f = Path(d) / f"{i}.wav"
                    render_project(module, snap, root, RenderSettings(path=f, sample_rate=int(snap.timing.sample_rate), range="selection", start_tick=t.start_tick, end_tick=t.end_tick),
                                   cancel=_EitherCancel(threading.Event(), tok), **dirs)
                    tok.check()
                    if not f.exists():                       # 음원이 없는 컴퓨터 등에서 렌더가 실패하면 음량을 맞추지 않고 들려준다
                        out.append(None)
                        continue
                    x, sr = sf.read(str(f), dtype="float32", always_2d=True)
                    out.append(loudness(x, sr, tok.check))
            return out

        def done(h):
            if h.state == "done":
                put(*h.result)
            elif h.state == "failed":
                self._say(tr("error.ai.failed", reason=type(h.exception).__name__), True)
        self.w.ctx.tasks.submit("task.ai_loudness", work, on_done=done)
        return True

    # ------------------------------------------------------------ 기억
    def set_memory(self, memory) -> bool:
        return memory == self.doc.extensions.memory or self.w.run_command(SetMemory(memory))
