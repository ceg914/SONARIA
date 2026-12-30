"""실시간 재생 서비스: 네이티브 엔진·오디오 장치·프로젝트 동기화·트랜스포트·장치 감시.

스레드 규칙(S2-04e·S2-04f)
- 오래 걸릴 수 있는 호출(악기 불러오기, 이벤트 컴파일·게시, 템포 맵, 오디오 클립 디코드, 장치 열기·닫기, 엔진 재구성)은
  모두 서비스 제어 스레드("sonaria-audio") 하나에서 순서대로 한다. GUI 스레드는 작업을 넣고 결과를 알림으로 받는다.
- 트랜스포트·실시간 음표·믹서 값·미터·위치 읽기는 엔진 명령 큐(잠금 대기 없음)나 원자 변수만 쓰므로 GUI 스레드에서 바로 부른다.
- 장치 감시 스레드("sonaria-audio-watch")는 장치 통계만 읽고, 끊김을 찾으면 복구 작업을 제어 스레드에 넣는다.
- GUI 스레드는 문서 스냅샷(document.Snapshot)을 넘긴다. 서비스는 GUI가 바꾸는 문서 사전을 직접 읽지 않는다.

이 모듈은 Qt를 쓰지 않는다. 알림은 notify(ServiceEvent) 콜백으로 보내며, 콜백은 제어·감시 스레드에서 불린다.
"""
from __future__ import annotations

import concurrent.futures as cf
import contextlib
import dataclasses
import functools
import logging
import os
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np

from . import compile as C
from . import devices as D
from .freeze import frozen_view

log = logging.getLogger("sonaria.audio")

MAX_BLOCK = 4096
IDLE_UNLOAD_S = 30.0      # 음표가 사라진 트랙의 악기를 내리기까지 기다리는 시간
STALL_MS = 500.0          # 콜백이 이 시간 동안 없으면 장치가 멈춘 것으로 본다
LOAD_PAUSE_S = 0.01       # 악기 불러오기 사이 쉬는 시간


def lower_thread_priority() -> bool:
    """서비스 제어 스레드(악기 불러오기·컴파일)를 GUI보다 낮은 우선순위로 둔다. 실패해도 계속한다.
    Linux: 스레드 nice +5, Windows: THREAD_PRIORITY_BELOW_NORMAL."""
    try:
        if os.name == "nt":
            import ctypes

            k32 = ctypes.windll.kernel32
            return bool(k32.SetThreadPriority(k32.GetCurrentThread(), -1))
        if hasattr(os, "setpriority"):
            os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 5)
            return True
    except (OSError, AttributeError):
        pass
    return False


@dataclass
class DeviceSettings:
    host_api: str = ""
    device_name: str = ""          # "" = 기본 장치, "null" = 가상 장치
    sample_rate: int = D.DEFAULT_RATE
    buffer_frames: int = D.DEFAULT_BUFFER


@dataclass
class ServiceEvent:
    kind: str                      # synced / device_opened / device_lost / device_recovered / device_failed / error
    key: str = ""                  # 문자열 키(알림 문구)
    params: dict = field(default_factory=dict)


def default_worker_threads() -> int:
    """STEP 0.5 측정: 16트랙 이상에서 4스레드가 가장 빨랐고 8트랙 이하는 차이가 작았다. 코어 수를 넘지 않게 최대 4."""
    return max(1, min(4, os.cpu_count() or 1))


def _uses_engine(fn):
    """GUI 스레드에서 바로 부르는 짧은 메서드. 도는 동안 엔진 교체(_rebuild_engine)를 막아, 얻은 엔진이 중간에 종료되지
    않게 한다(TD-81). 제어 스레드의 완료를 기다리는 코드는 이 안에 두지 않는다."""
    @functools.wraps(fn)
    def run(self, *args, **kwargs):
        with self._lock:
            return fn(self, *args, **kwargs)
    return run


class AudioEngineService:
    def __init__(self, module, *, sample_rate: int = D.DEFAULT_RATE, worker_threads: int | None = None,
                 search_dirs: list[Path] | None = None, profile_dirs: list[Path] | None = None,
                 default_spec: C.BackendSpec | None | str = "auto", notify: Callable[[ServiceEvent], None] | None = None,
                 watchdog_interval: float = 0.1, stall_ms: float = STALL_MS, idle_unload_s: float = IDLE_UNLOAD_S):
        self.module = module
        self.sample_rate = int(sample_rate)
        self.worker_threads = worker_threads or default_worker_threads()
        self.search_dirs = search_dirs if search_dirs is not None else C.library_search_dirs()
        self.profile_dirs = profile_dirs or []
        self.default_spec = default_spec
        self.notify = notify or (lambda ev: None)
        self.stall_ms = stall_ms
        self.idle_unload_s = idle_unload_s
        self.available = list(module.available_backends())
        self.heavy_calls: list[tuple[str, int]] = []   # (동작, 스레드 ID): S2-04e 검사용
        self._lock = threading.RLock()                  # 엔진 교체와 GUI 호출의 순서(짧게만 잡는다)
        self._engine = self._new_engine(self.sample_rate)
        self._ctl = cf.ThreadPoolExecutor(max_workers=1, thread_name_prefix="sonaria-audio")
        self._ctl_thread_id: int | None = None
        self._src = None
        self._root: Path | None = None
        self._loaded: dict[str, tuple[int, tuple]] = {}  # 트랙 ID → (엔진 트랙, 백엔드 키)
        self._last_active: dict[str, float] = {}
        self._live_tracks: set[str] = set()
        self._active: set[str] = set()
        self._click: int | None = None
        self._tempo_cache = None
        self._events_cache = None
        self._events_end: int | None = None
        self._regions_cache = None
        self._automation_cache: list = []
        self._compiled_switches: dict = {}
        # STEP 2 ADDENDUM: 트랙 인서트 체인 중 마지막으로 엔진에 밀어넣은 상태(엔진 트랙 id로 키를 둔다 —
        # 모델 track_id가 아니라, 트랙이 다시 만들어지면(악기 변경 등) eid가 바뀌어 캐시가 저절로 무효화됨).
        self._effect_cache: dict[int, tuple] = {}
        self._ir_bad: dict[tuple[int, str], tuple] = {}   # 못 쓰는 캐비닛 응답. 내장 응답으로 소리 낸다
        self._latency = self._floor = 0
        self._master_effect_cache: tuple = ()
        self._buffers: dict[str, tuple[int, str, float]] = {}  # 자산 ID → (버퍼 ID, 경로, 수정 시각)
        self._next_buffer = 1
        self.track_index: dict[str, int] = {}
        self.problems: list[tuple[str, str, str]] = []
        self.metronome = False
        self.count_in_bars = 0
        self.play_start_tick = 0
        # 엔진의 playing과 position은 다음 콜백에서야 바뀐다. 그 사이에 온 요청은 마지막으로 시킨 것을 기준으로 판단한다
        self._want_play = False
        self._aim_tick: int | None = None     # 멈춘 상태에서 옮긴 위치
        self.device: DeviceSettings | None = None
        self.device_choice: D.DeviceChoice | None = None
        self._device_open = False
        self._recovering = False
        self.recoveries: list[dict] = []
        self._pending_src = None
        self._pending_cs = None
        self._pending_notes = None
        self._pending_full = False
        self._clip_cache: dict[str, object] | None = None   # 클립 ID → EventArrays
        # 클립 ID → (계산에 쓴 Clip, {음표 ID: span}). 재생 중 편집 때 바뀐 음표만 다시 계산한다(S2-11h)
        self._span_cache: dict[str, tuple[object, dict]] = {}
        self._clip_track: dict[str, int] = {}               # 클립 ID → 컴파일할 때의 엔진 트랙
        self._note_clip: dict[str, str] = {}                # 음표 ID → 클립 ID(삭제된 음표의 클립 찾기)
        self._compiled_index: dict[str, int] = {}
        self._pending_lock = threading.Lock()
        self._sync_queued = False
        self._closed_ok = False
        self._close_lock = threading.Lock()
        self._watch_stop = threading.Event()
        self._watch = threading.Thread(target=self._watch_loop, args=(watchdog_interval,), name="sonaria-audio-watch",
                                       daemon=True)
        self._watch.start()

    # ------------------------------------------------------------------ 내부 도우미
    def _new_engine(self, sr: int):
        e = self.module.Engine(float(sr), MAX_BLOCK, 960)
        e.set_worker_realtime(True)
        if self.worker_threads > 1:
            e.set_worker_threads(self.worker_threads)
        return e

    @property
    def engine(self):
        with self._lock:
            return self._engine

    @contextlib.contextmanager
    def using_engine(self):
        """블록 안에서는 엔진이 교체·종료되지 않는다. 서비스 밖에서 엔진을 직접 부를 때 쓴다. 짧게만 잡는다."""
        with self._lock:
            yield self._engine

    def _mark(self, what: str) -> None:
        self.heavy_calls.append((what, threading.get_ident()))

    def submit(self, fn, *args) -> cf.Future:
        def run():
            if self._ctl_thread_id != threading.get_ident():
                self._ctl_thread_id = threading.get_ident()
                lower_thread_priority()
            return fn(*args)
        return self._ctl.submit(run)

    # ------------------------------------------------------------------ 프로젝트 동기화(제어 스레드)
    def load_project(self, snapshot, project_root: Path | None) -> cf.Future:
        """프로젝트 전환: 엔진을 비우고(정지·패닉 포함) 새 프로젝트로 채운다."""
        return self.submit(self._sync, snapshot, Path(project_root) if project_root else None, True)

    def update(self, snapshot, changes=None, clip_notes: dict | None = None) -> cf.Future | None:
        """편집 반영. 이미 대기 중인 동기화가 있으면 스냅샷만 최신으로 바꾸고 바뀐 범위는 합친다(여러 편집을 한 번에 반영).
        changes(document.ChangeSet)를 주면 바뀐 클립만 다시 컴파일한다. None이면 전체."""
        with self._pending_lock:
            self._pending_src = snapshot
            if clip_notes is not None and not self._pending_full:
                self._pending_notes = {**(self._pending_notes or {}), **clip_notes}
            else:
                self._pending_notes = None
            if changes is None or self._pending_full:
                self._pending_full = True
                self._pending_cs = None
            else:
                if self._pending_cs is None:
                    from ..model.document import ChangeSet

                    self._pending_cs = ChangeSet()
                self._pending_cs.merge(changes)
            if self._sync_queued:
                return None
            self._sync_queued = True
        return self.submit(self._sync_pending)

    def _sync_pending(self):
        with self._pending_lock:
            src = self._pending_src
            cs = None if self._pending_full else self._pending_cs
            notes = None if self._pending_full else self._pending_notes
            self._pending_src = None
            self._pending_cs = None
            self._pending_notes = None
            self._pending_full = False
            self._sync_queued = False
        if src is None:
            return None
        if cs is not None and notes is not None and self._light_sync(src, cs, notes):
            return self.problems
        return self._sync(src, self._root, False, cs)

    def _light_sync(self, src, cs, clip_notes: dict) -> bool:
        """음표·클립만 바뀐 편집: 전체 색인·악기 계획 없이 바뀐 클립만 다시 컴파일한다(GUI가 넘긴 클립별 음표 목록 사용).
        트랙·템포·악기·믹서가 바뀌었거나, 아직 악기가 없는 트랙에 음이 생기면 False(전체 동기화로)."""
        if cs.timing or cs.tracks or cs.other or self._clip_cache is None or self._src is None:
            return False
        dirty = set(cs.clips)
        for nid in cs.notes:
            n = src.notes.get(nid)
            dirty.add(n.clip_id if n is not None else self._note_clip.get(nid, ""))
        dirty.discard("")
        if not dirty <= set(clip_notes):
            return False
        for cid in dirty:
            c = src.clips.get(cid)
            if c is not None and c.track_id in src.tracks and src.tracks[c.track_id].freeze is not None:
                return False  # 프리즈가 아직 맞는지 다시 봐야 한다
            if c is not None and c.track_id not in self.track_index and clip_notes[cid]:
                return False  # 새로 소리 낼 트랙: 악기를 올려야 한다
        self._mark("sync_light")
        t0 = time.perf_counter()
        tm = C.TempoMap(list(src.timing.tempo), src.timing.sample_rate, C.PPQ)
        changed = False
        for cid in dirty:
            old = self._clip_cache.pop(cid, None)
            c = src.clips.get(cid)
            if c is None or c.track_id not in self.track_index:
                self._span_cache.pop(cid, None)
                changed = changed or old is not None
                continue
            ti = self.track_index[c.track_id]
            ids = clip_notes[cid]
            entry = self._span_cache.get(cid)
            if entry is None or entry[0] != c or len(entry[1]) > 2 * len(ids) + 64:
                entry = (c, {})  # 클립이 옮겨졌거나 길이가 바뀌면 모든 음표를 다시 계산
                self._span_cache[cid] = entry
                recompute = None
            else:
                recompute = cs.notes
            new = C.compile_clip_events(src, c, ti, None, tm, ids, cache=entry[1], recompute=recompute)
            self._clip_cache[cid] = new
            self._clip_track[cid] = ti
            for nid in ids:
                self._note_clip[nid] = cid
            changed = changed or not new.equals(old)  # 바뀐 클립만 비교한다(전체 배열 비교는 GIL을 수 ms 잡음)
        end = C.song_end_tick(src) + 4 * 3840
        if src.loop is not None:
            end = max(end, src.loop.end_tick + 4 * 3840)
        e = self.engine
        if changed or end != self._events_end or self._events_cache is None:
            parts = [self._clip_cache[c] for c in sorted(self._clip_cache)]
            parts.append(C.metronome_events(src, self._click, end))
            evs = C.concat_all(parts, C._yield)
            e.set_events_arrays(*evs.cols())
            self._events_cache = evs
            self._events_end = end
        else:
            evs = self._events_cache
        self._src = src
        self.notify(ServiceEvent("synced", params={"problems": self.problems, "tracks": len(self._loaded),
                                                   "events": len(evs), "seconds": time.perf_counter() - t0,
                                                   "reset": False, "light": True}))
        return True

    def close_project(self) -> cf.Future:
        return self.submit(self._clear)

    def _clear(self):
        self._mark("clear_all")
        self.engine.clear_all()
        self._reset_caches()
        self._want_play, self._aim_tick = False, None      # 엔진도 멈추고 처음으로 간다
        self._src = None
        self._root = None

    def _reset_caches(self):
        self._loaded.clear()
        self._click = None
        self._tempo_cache = self._events_cache = self._regions_cache = None
        self._automation_cache = []
        self._routes_cache = []
        self._compiled_switches = {}
        self._events_end = None
        self._buffers.clear()
        self.track_index = {}
        self._effect_cache.clear()
        self._ir_bad.clear()
        self._master_effect_cache = ()
        self._clip_cache = None
        self._clip_track = {}
        self._note_clip = {}
        self._compiled_index = {}
        self._span_cache = {}

    def _compile_events(self, src, ix, changes, end: int):
        """클립별 캐시로 이벤트를 만든다. 템포·트랙 배치가 바뀌었거나 바뀐 범위를 모르면 전체를 다시 만든다."""
        tm = ix.tempo_map()
        # 악기가 바뀌면 키스위치와 주법의 소리 모양이 달라진다
        switches = {t: C.switches_of(src, t) for t in self.track_index}
        full = (changes is None or changes.timing or switches != self._compiled_switches or self._clip_cache is None or self.track_index != self._compiled_index)
        if full:
            self._clip_cache, self._clip_track, self._note_clip = {}, {}, {}
            self._span_cache = {}  # 템포가 바뀌면 연주 표현의 tick 환산이 달라진다
            dirty = set(src.clips)
        else:
            dirty = set(changes.clips)
            for nid in changes.notes:
                n = src.notes.get(nid)
                dirty.add(n.clip_id if n is not None else self._note_clip.get(nid, ""))
            dirty.discard("")
        for cid in dirty:
            self._clip_cache.pop(cid, None)
            c = src.clips.get(cid)
            if c is None or c.track_id not in self.track_index:
                continue
            ti = self.track_index[c.track_id]
            entry = (c, {})
            self._span_cache[cid] = entry
            self._clip_cache[cid] = C.compile_clip_events(src, c, ti, ix, tm, cache=entry[1])
            self._clip_track[cid] = ti
            for nid in ix.notes_by_clip.get(cid, ()):
                self._note_clip[nid] = cid
        self._compiled_index = dict(self.track_index)
        self._compiled_switches = switches
        parts = [self._clip_cache[c] for c in sorted(self._clip_cache)]
        parts.append(C.metronome_events(src, self._click, end))
        return C.concat_all(parts, C._yield)

    def _sync(self, src, root: Path | None, reset: bool, changes=None):
        self._mark("sync")
        e = self.engine
        raw = src
        src, self.freeze_states = frozen_view(src, root, self.search_dirs, looping=self._loop_enabled)
        live = tuple(sorted(t for t, s in self.freeze_states.items() if s == "ok"))
        if live != self._frozen_live:
            self._frozen_live, changes = live, None  # 재생 원본이 바뀐 트랙이 있다. 처음부터 다시 만든다
        t0 = time.perf_counter()
        if reset:
            e.clear_all()
            self._reset_caches()
            self._want_play, self._aim_tick = False, None      # 엔진도 멈추고 처음으로 간다
            self._last_active.clear()
        ix = C.Index(src)
        plan = C.plan_tracks(src, root, search_dirs=self.search_dirs, profile_dirs=self.profile_dirs,
                             default_spec=self.default_spec, available=self.available, sample_rate=self.sample_rate,
                             index=ix)
        now = time.monotonic()
        problems: list[tuple[str, str, str]] = []
        desired: dict[str, C.TrackPlan] = {}
        self._active = {tp.track_id for tp in plan.tracks if tp.has_notes}
        for tp in plan.tracks:
            if tp.spec is None:
                if tp.has_notes:
                    problems.append((tp.track_id, tp.problem, tp.problem_detail))
                continue
            active = tp.has_notes or tp.track_id in self._live_tracks
            if active:
                self._last_active[tp.track_id] = now
            recent = now - self._last_active.get(tp.track_id, -1e9) < self.idle_unload_s
            if active or (tp.track_id in self._loaded and recent):
                desired[tp.track_id] = tp
        for tid, (eid, key) in list(self._loaded.items()):
            tp = desired.get(tid)
            if tp is None or tp.spec.key() != key:
                self._automation_cache = self._regions_cache = None
                self._routes_cache = None  # 엔진이 그 트랙의 경로를 지웠으니 다시 보낸다
                e.remove_track(eid)   # 비활성·삭제·악기 변경: 백엔드를 내린다(제어 스레드, 실시간 경로 밖)
                del self._loaded[tid]
                self._effect_cache.pop(eid, None)  # eid가 나중에 재사용되면 새 트랙 몫이라 체인을 다시 밀어야 함
        loads = 0
        for tid, tp in desired.items():
            if tid in self._loaded:
                continue
            if loads:
                time.sleep(LOAD_PAUSE_S)  # 악기를 여러 개 불러올 때 CPU를 조금씩 양보한다(열기 직후 GUI·저장과 겹침)
            loads += 1
            s = tp.spec
            try:
                eid = e.add_track(tp.name, s.kind, s.path, s.bank, s.program, s.polyphony, False, "standard")
            except Exception as ex:  # noqa: BLE001 - 음원 문제는 그 트랙만 소리 없음으로 처리
                problems.append((tid, "audio.problem.load_failed", str(ex)[:200]))
                continue
            self._loaded[tid] = (eid, s.key())
            if tp.compensation:
                e.set_track_compensation(eid, tp.compensation, True, -1)
        if self._click is None:
            self._click = e.add_track("click", "click")
            e.set_metronome(self._click, self.metronome)
        self.track_index = {tid: eid for tid, (eid, _) in self._loaded.items()}
        tempo = [(p.tick, p.bpm) for p in src.timing.tempo]
        if tempo != self._tempo_cache and changes is not None:
            changes.timing = True
        if tempo != self._tempo_cache:
            e.set_tempo_map(tempo)
            self._tempo_cache = tempo
        end = plan.end_tick + 4 * 3840
        if src.loop is not None:
            end = max(end, src.loop.end_tick + 4 * 3840)
        evs = self._compile_events(src, ix, changes, end)
        if not evs.equals(self._events_cache):
            e.set_events_arrays(*evs.cols())
            self._events_cache = evs
        self._events_end = end
        regions = self._sync_regions(src, root, problems)
        if regions != self._regions_cache:
            e.set_audio_regions(regions)
            self._regions_cache = regions
        lanes = C.automation_specs(src, self.track_index)
        if lanes != self._automation_cache:
            e.set_automation(lanes)
            self._automation_cache = lanes
        problems += [(t, f"audio.problem.freeze_{s}", "") for t, s in self.freeze_states.items() if s not in ("ok", "loop")]
        self._root = root
        self._apply_mix(src)
        problems += self.ir_problems
        if src.loop is not None:
            e.set_loop_ticks(src.loop.start_tick, src.loop.end_tick, self._loop_enabled)
        self._src = raw
        self.problems = problems
        self.notify(ServiceEvent("synced", params={"problems": problems, "tracks": len(self._loaded),
                                                   "events": len(evs), "seconds": time.perf_counter() - t0,
                                                   "reset": reset}))
        return problems

    def _sync_regions(self, src, root, problems) -> list[tuple]:
        used = {c.asset_id for c in src.clips.values() if c.asset_id is not None and c.track_id in self.track_index}
        ids: dict[str, int] = {}
        for aid in used:
            a = src.assets.get(aid)
            if a is None or root is None:
                continue
            path = (root / a.path)
            try:
                mtime = path.stat().st_mtime
            except OSError:
                problems.append(("", "audio.problem.asset_missing", a.path))
                continue
            cur = self._buffers.get(aid)
            if cur is None or cur[1] != str(path) or cur[2] != mtime:
                try:
                    data = load_audio_file(path, self.sample_rate)
                except AudioDecodeError as ex:
                    problems.append(("", ex.key, a.path))
                    continue
                bid = cur[0] if cur else self._next_buffer
                if cur is None:
                    self._next_buffer += 1
                self.engine.load_audio_buffer(bid, data)
                self._buffers[aid] = (bid, str(path), mtime)
            ids[aid] = self._buffers[aid][0]
        return C.audio_regions(src, self.track_index, ids, self.sample_rate)

    # ------------------------------------------------------------------ 믹서(어느 스레드든, 잠금 대기 없음)
    @staticmethod
    def _sync_effect_chain(old_effects: tuple, new_effects: tuple, chain_setter, param_setter, enabled_setter, ir_setter=None) -> None:
        """구조(타입·순서·instance_id)가 바뀌었을 때만 chain_setter를 부른다. set_*_effect_chain은
        controlMutex_를 쥐고, 장치가 재생 중이면 작업 스레드의 ack를 최대 2초까지 기다릴 수 있는 무거운
        호출이라(engine.hpp의 waitForTrackChainAck), 구조가 그대로인데도 매번 부르면 재생 중 체인 편집이
        다른 믹서 조작과 섞일 때 이 호출(GUI 스레드에서 직접 부름, apply_mix)이 멈출 수 있다. 파라미터·
        바이패스는 가볍지만(기다리지 않음) 그래도 바뀐 것만 보낸다."""
        old_struct = tuple((fx.type_id, fx.instance_id) for fx in old_effects)
        new_struct = tuple((fx.type_id, fx.instance_id) for fx in new_effects)
        if old_struct != new_struct:
            chain_setter([(fx.type_id, fx.instance_id) for fx in new_effects])
            old_by_id = {}  # 구조가 바뀌면 재사용 여부를 엔진이 판단하므로, 여기서는 모든 값을 다시 보낸다
        else:
            old_by_id = {fx.instance_id: fx for fx in old_effects}
        for fx in new_effects:
            prev = old_by_id.get(fx.instance_id)
            if prev is None or prev.params != fx.params:
                for name, value in fx.params.items():
                    param_setter(fx.instance_id, name, float(value))
            if prev is None or prev.enabled != fx.enabled:
                enabled_setter(fx.instance_id, fx.enabled)
        was = {fx.instance_id: fx.asset_id for fx in old_effects}
        for fx in new_effects:
            if ir_setter is not None and was.get(fx.instance_id) != fx.asset_id:
                ir_setter(fx.instance_id, fx.asset_id)

    freeze_states: dict = {}
    _frozen_live: tuple = ()
    master_ab: float | None = None  # 값이 있으면 마스터 체인을 끄고 이만큼(dB) 맞춰 듣는다. 문서와 내보내기에는 영향이 없다

    def _put_ir(self, src, eid: int, inst: str, asset_id: str | None) -> None:
        self._ir_bad.pop((eid, inst), None)
        data = np.zeros((0, 2), dtype=np.float32)
        if asset_id is not None:
            try:
                data = C.load_ir(src, self._root, asset_id, self.sample_rate)
            except AudioDecodeError as ex:
                self._ir_bad[eid, inst] = ("", ex.key, src.assets[asset_id].path if asset_id in src.assets else asset_id)
        self.engine.set_effect_resource(eid, inst, data)

    @property
    def ir_problems(self) -> list:
        used = {(eid, f.instance_id) for eid, fx in ((-1, self._master_effect_cache), *self._effect_cache.items()) for f in fx}
        return [v for k, v in self._ir_bad.items() if k in used]

    def _apply_mix(self, src) -> None:
        e = self.engine
        states = C.mix_states(src)
        for tid, eid in self.track_index.items():
            m = states.get(tid)
            if m is None:
                continue
            e.set_track_gain_db(eid, float(m.gain_db))
            e.set_track_pan(eid, float(m.pan))
            e.set_track_mute(eid, bool(m.mute))
            strip = src.mix.get(tid)
            new_effects = strip.insert_effects if strip is not None else ()
            self._sync_effect_chain(
                self._effect_cache.get(eid, ()), new_effects,
                lambda spec, eid=eid: e.set_track_effect_chain(eid, spec),
                lambda inst, name, val, eid=eid: e.set_track_effect_param(eid, inst, name, val),
                lambda inst, on, eid=eid: e.set_track_effect_enabled(eid, inst, on),
                lambda inst, aid, eid=eid: self._put_ir(src, eid, inst, aid))
            self._effect_cache[eid] = new_effects
        routes = C.routes(src, self.track_index)
        if routes != self._routes_cache:
            struct = [(t, o, [(x[0], x[2]) for x in s]) for t, o, s in routes]
            if self._routes_cache is not None and struct == [(t, o, [(x[0], x[2]) for x in s]) for t, o, s in self._routes_cache]:
                for t, _o, sends in routes:                       # 양만 바뀌었으면 경로를 다시 만들지 않는다
                    for to, db, _pre in sends:
                        e.set_send_level(t, to, db)
            else:
                e.set_routing(routes)
            self._routes_cache = routes
        ab, fx = self.master_ab, src.master.insert_effects
        if ab is not None:
            fx = tuple(f.model_copy(update={"enabled": False}) for f in fx)
        e.set_master_gain_db(float(src.master.gain_db) + (ab or 0.0))
        self._sync_effect_chain(self._master_effect_cache, fx, e.set_master_effect_chain, e.set_master_effect_param, e.set_master_effect_enabled,
                                lambda inst, aid: self._put_ir(src, -1, inst, aid))
        self._master_effect_cache = fx
        self._latency = int(e.output_latency)

    def _mix_view(self, src):
        """프리즈로 재생 중인 트랙의 이펙터는 이미 소리에 들어 있다. 다시 걸지 않는다."""
        if not self._frozen_live:
            return src
        mix = {k: m.model_copy(update={"insert_effects": ()}) if k in self._frozen_live else m for k, m in src.mix.items()}
        return dataclasses.replace(src.snapshot() if hasattr(src, "snapshot") else src, mix=mix)

    @_uses_engine
    def apply_mix(self, snapshot) -> None:
        """믹서 값만 바뀐 경우(GUI 스레드에서 바로). 이벤트를 다시 컴파일하지 않는다."""
        self._apply_mix(self._mix_view(snapshot))

    # ------------------------------------------------------------------ 트랜스포트(GUI 스레드에서 바로)
    _loop_enabled = False

    def tempo_map(self):
        if self._src is None:
            return None
        return C.TempoMap(list(self._src.timing.tempo), self.sample_rate, C.PPQ)

    @_uses_engine
    def position_samples(self) -> int:
        return int(self.engine.position)

    @_uses_engine
    def position_tick(self) -> int:
        """곡 위치(tick). 카운트인·pre-roll 중에는 음수."""
        tm = self.tempo_map()
        pos = self.position_samples()
        if tm is None:
            return 0
        if self._latency and pos > 0 and self.engine.playing:  # 지금 들리는 소리는 이펙터 지연만큼 앞의 것이다
            lp = self._src.loop if self._src is not None and self._loop_enabled else None
            lo = max([x for x in (self._floor, tm.tick_to_sample(lp.start_tick) if lp else 0) if x <= pos], default=0)
            pos = max(lo, pos - self._latency)
        if pos >= 0:
            return tm.sample_to_tick(pos)
        return -tm.sample_to_tick(-pos)

    @_uses_engine
    def is_playing(self) -> bool:
        return bool(self.engine.playing)

    def play_requested(self) -> bool:
        """마지막으로 시킨 것이 재생인지. 엔진이 아직 따라오지 않았어도 바로 바뀐다."""
        return self._want_play

    @_uses_engine
    def play(self) -> None:
        e = self.engine
        if e.playing and self._want_play:
            return
        tm = self.tempo_map()
        if self._aim_tick is not None:
            self.play_start_tick, self._floor = self._aim_tick, tm.tick_to_sample(self._aim_tick) if tm else 0
        else:
            pos = self.position_samples()
            self.play_start_tick = tm.sample_to_tick(max(0, pos)) if tm else 0
            self._floor = max(0, pos)
        self._want_play, self._aim_tick = True, None
        if self.count_in_bars > 0 and self._src is not None and self._click is not None:
            beats, beat_samples, bpb = C.count_in_params(self._src, self.play_start_tick, self.count_in_bars,
                                                        self.sample_rate)
            e.play(beats, beat_samples, bpb, self._click)
        else:
            e.play()

    @_uses_engine
    def pause(self) -> None:
        self._want_play = False
        self.engine.stop()

    @_uses_engine
    def stop(self) -> None:
        """정지: 보유 음을 해제하고 재생을 시작한 위치로 돌아간다."""
        e = self.engine
        self._want_play = False
        e.stop()
        self._aim_tick = int(self.play_start_tick)
        e.seek_tick(self._aim_tick)

    @_uses_engine
    def seek_tick(self, tick: int) -> None:
        tick = max(0, int(tick))
        self.engine.seek_tick(tick)
        tm = self.tempo_map()
        self._floor = tm.tick_to_sample(tick) if tm else 0
        if not self._want_play:
            self.play_start_tick = self._aim_tick = tick

    @_uses_engine
    def set_loop(self, start_tick: int, end_tick: int, enabled: bool) -> None:
        self._loop_enabled = bool(enabled)
        if enabled:
            self.engine.set_loop_ticks(int(start_tick), int(end_tick), True)
        else:
            self.engine.set_loop_ticks(0, 0, False)
        if self.freeze_states:
            self.submit(self._refresh_freeze)

    def _refresh_freeze(self):
        """반복을 켜고 끄면 프리즈한 소리를 쓸 수 있는 트랙이 달라진다. 달라졌을 때만 다시 맞춘다."""
        if self._src is None:
            return
        states = frozen_view(self._src, self._root, self.search_dirs, looping=self._loop_enabled)[1]
        if states != self.freeze_states:
            self._sync(self._src, self._root, False)

    @_uses_engine
    def set_metronome(self, on: bool) -> None:
        self.metronome = bool(on)
        if self._click is not None:
            self.engine.set_metronome(self._click, self.metronome)

    @_uses_engine
    def panic(self) -> None:
        self.engine.panic()

    @_uses_engine
    def live_note(self, track_id: str, key: int, velocity: int, on: bool, duration_ms: float = 0.0) -> bool:
        """실시간 연주·미리 듣기. 트랙 악기가 아직 올라가 있지 않으면 올리기를 요청하고 False."""
        eid = self.track_index.get(track_id)
        if eid is None:
            if on and track_id not in self._live_tracks and self._src is not None:
                self._live_tracks.add(track_id)
                self.update(self._src)
            return False
        dur = int(round(duration_ms * self.sample_rate / 1000.0)) if on and duration_ms > 0 else 0
        self.engine.live_note(eid, int(key), int(velocity), bool(on), dur)
        return True

    @_uses_engine
    def meters(self) -> dict:
        m = self.engine.meters()
        back = {eid: tid for tid, eid in self.track_index.items()}
        return {**m, "tracks": {back[eid]: v for eid, v in m["tracks"].items() if eid in back},
                "rms": {back[eid]: v for eid, v in m["rms"].items() if eid in back}}

    @_uses_engine
    def reductions(self) -> dict:
        """채널마다 컴프레서·게이트·리미터가 지난번 읽은 뒤로 가장 크게 줄인 양(dB). 마스터는 ""이다."""
        out = {}
        for tid, eid, fx in [("", -1, self._master_effect_cache), *((t, i, self._effect_cache.get(i, ())) for t, i in list(self.track_index.items()))]:
            v = [self.engine.take_reduction(eid, f.instance_id) for f in fx if f.enabled and f.type_id in ("builtin.compressor", "builtin.gate", "builtin.limiter")]
            if v:
                out[tid] = max(v)
        return out

    @_uses_engine
    def stats(self) -> dict:
        e = self.engine
        out = {"engine": e.stats(), "device": None, "sample_rate": self.sample_rate,
               "worker_threads": e.worker_threads, "worker_realtime": e.worker_realtime_applied}
        if self._device_open and e.device_open:
            out["device"] = e.device_stats(False)
        return out

    # ------------------------------------------------------------------ 장치(제어 스레드)
    def list_devices(self) -> tuple[list[dict], list[dict]]:
        return list(self.module.list_devices()), list(self.module.host_apis())

    def probe(self, index: int, buffer_frames: int) -> list[dict]:
        return list(self.module.probe_formats(index, [float(r) for r in D.ALLOWED_RATES], buffer_frames))

    def open_device(self, settings: DeviceSettings) -> cf.Future:
        return self.submit(self._open_device, settings, True)

    def close_device(self) -> cf.Future:
        return self.submit(self._close_device)

    def _close_device(self):
        self._mark("close_device")
        self._device_open = False
        e = self.engine
        e.stop_device()
        e.close_device()

    def _open_device(self, settings: DeviceSettings, announce: bool = True):
        """설정 검증 → 장치 선택 → (샘플레이트가 다르면 엔진 재구성) → 열기·시작. 재생 상태는 유지한다."""
        self._mark("open_device")
        D.validate(int(settings.sample_rate), int(settings.buffer_frames))
        devices, apis = (([], []) if settings.device_name == D.NULL_DEVICE else self.list_devices())
        choice, notice = D.select(devices, apis, settings.host_api, settings.device_name)
        if not choice.null:
            D.check_formats(self.probe(choice.index, int(settings.buffer_frames)), int(settings.sample_rate))
        if self._device_open:
            self._close_device()
        if int(settings.sample_rate) != self.sample_rate:
            self._rebuild_engine(int(settings.sample_rate))
        e = self.engine
        e.open_device(choice.index, float(settings.sample_rate), int(settings.buffer_frames), choice.null, 0.0, False, True)
        e.start_device()
        # 새로 만든 엔진(샘플레이트 변경)에 넣은 탐색·재생 명령은 첫 콜백에서 처리된다. 첫 콜백이 지나기 전에 돌아가면
        # 위치·재생 여부를 옛 값(0, 정지)으로 읽는다. Windows는 첫 콜백이 늦어 S2-05f가 그 순간을 봤다(STEP 2 Windows CI).
        deadline = time.monotonic() + 0.5
        while e.device_stats(False).get("callbacks", 0) == 0 and time.monotonic() < deadline:
            time.sleep(0.002)
        self.device = settings
        self.device_choice = choice
        self._device_open = True
        if announce:
            st = e.device_stats(False)
            self.notify(ServiceEvent("device_opened", notice, {"device": st.get("device_name", ""),
                                                               "host_api": st.get("host_api", ""),
                                                               "sample_rate": st.get("actual_sample_rate", 0),
                                                               "buffer": int(settings.buffer_frames),
                                                               "latency_ms": 1000.0 * st.get("reported_output_latency", 0.0)}))
        return choice, notice

    def _rebuild_engine(self, sr: int):
        """샘플레이트 변경: 새 엔진에 프로젝트를 다시 올리고 재생 상태(위치 tick, 재생 여부)를 옮긴다."""
        self._mark("rebuild_engine")
        old = self.engine
        was_playing = self._want_play
        tm_old = self.tempo_map()
        pos = int(old.position)
        tick = tm_old.sample_to_tick(max(0, pos)) if tm_old else 0
        new = self._new_engine(sr)
        with self._lock:
            self._engine = new
            self.sample_rate = sr
        self._reset_caches()
        if self._src is not None:
            self._sync(self._src, self._root, False)
        new.seek_tick(tick)
        if self._loop_enabled and self._src is not None and self._src.loop is not None:
            new.set_loop_ticks(self._src.loop.start_tick, self._src.loop.end_tick, True)
        if was_playing:
            new.play()
        if not old.shutdown():
            log.warning("이전 엔진을 제한 시간 안에 종료하지 못했습니다")

    # ------------------------------------------------------------------ 장치 감시·복구
    def _idle_tracks(self) -> list[str]:
        """음표가 없어진 지 idle_unload_s가 지난, 아직 올라가 있는 트랙."""
        now = time.monotonic()
        return [tid for tid in list(self._loaded) if tid not in self._active and tid not in self._live_tracks
                and now - self._last_active.get(tid, now) >= self.idle_unload_s]

    def _watch_loop(self, interval: float):
        last_idle_check = time.monotonic()
        while not self._watch_stop.wait(interval):
            now = time.monotonic()
            if now - last_idle_check >= min(1.0, max(0.1, self.idle_unload_s / 2)):
                last_idle_check = now
                if self._src is not None and self._idle_tracks() and not self._sync_queued:
                    self.submit(self._sync, self._src, self._root, False, None)  # 유휴 악기 내리기(S2-09c)
            if not self._device_open or self._recovering:
                continue
            try:
                e = self.engine
                if not e.device_open:
                    continue
                st = e.device_stats(False)
            except Exception:  # noqa: BLE001 - 엔진 교체 중 등
                continue
            age = st.get("last_callback_age_ms", -1.0)
            lost = bool(st.get("finished")) or (age is not None and age > self.stall_ms) or not st.get("running", True)
            if lost:
                self._recovering = True
                detected = time.monotonic()
                reason = "finished" if st.get("finished") else ("stall" if age > self.stall_ms else "stopped")
                self.submit(self._recover, reason, detected, age)

    def _recover(self, reason: str, detected: float, age_ms: float):
        self._mark("recover")
        e = self.engine
        was_playing = self._want_play
        pos_before = int(e.position)
        self.notify(ServiceEvent("device_lost", "audio.notice.device_lost", {"reason": reason}))
        try:
            try:
                e.stop_device()
                e.close_device()
            except Exception:  # noqa: BLE001
                pass
            self._device_open = False
            settings = self.device or DeviceSettings()
            tried = [settings]
            if settings.device_name not in ("", D.NULL_DEVICE):
                tried.append(DeviceSettings("", "", settings.sample_rate, settings.buffer_frames))
            tried.append(DeviceSettings("", D.NULL_DEVICE, settings.sample_rate, settings.buffer_frames))
            last = None
            for s in tried:
                try:
                    self._open_device(s, announce=False)
                    break
                except Exception as ex:  # noqa: BLE001
                    last = ex
            else:
                self.notify(ServiceEvent("device_failed", "audio.notice.device_failed", {"detail": str(last)[:200]}))
                return
            rec = {"reason": reason, "detect_age_ms": age_ms, "recover_ms": 1000.0 * (time.monotonic() - detected),
                   "was_playing": was_playing, "playing_after": bool(self.engine.playing),
                   "position_before": pos_before, "position_after": int(self.engine.position),
                   "device": (self.device_choice.name if self.device_choice else "")}
            self.recoveries.append(rec)
            self.notify(ServiceEvent("device_recovered", "audio.notice.device_recovered", rec))
        finally:
            self._recovering = False

    # ------------------------------------------------------------------ 종료
    def shutdown(self, timeout_ms: int = 5000) -> bool:
        """엔진까지 해제했으면 True. 겹쳐 부르면 앞의 종료를 기다리고, False 뒤에 다시 부르면 이어서 끝낸다."""
        with self._close_lock:
            if self._closed_ok:
                return True
            self._watch_stop.set()
            self._watch.join(timeout=2.0)
            self._ctl.shutdown(wait=True, cancel_futures=True)
            e = self.engine
            try:
                if self._device_open:
                    e.stop_device()
                    e.close_device()
            except Exception:  # noqa: BLE001
                pass
            self._closed_ok = bool(e.shutdown(timeout_ms))
            if not self._closed_ok:
                log.warning("재생 엔진을 제한 시간 안에 종료하지 못했습니다")
            return self._closed_ok


# ---------------------------------------------------------------- 오디오 파일 읽기(오디오 클립)
class AudioDecodeError(Exception):
    def __init__(self, key: str):
        super().__init__(key)
        self.key = key


def load_audio_file(path: Path, sample_rate: int):
    """float32 (frames, 1|2) 배열. 샘플레이트가 다르면 FFmpeg로 바꾼다(없으면 거부). 3채널 이상은 앞 두 채널만."""
    import numpy as np
    import soundfile as sf

    try:
        data, sr = sf.read(str(path), dtype="float32", always_2d=True)
    except Exception as ex:  # noqa: BLE001
        raise AudioDecodeError("audio.problem.decode_failed") from ex
    if data.shape[1] > 2:
        data = data[:, :2]
    if sr != sample_rate:
        ff = shutil.which("ffmpeg")
        if ff is None:
            raise AudioDecodeError("audio.problem.resample_needs_ffmpeg")
        ch = data.shape[1]
        p = subprocess.run([ff, "-v", "error", "-i", str(path), "-f", "f32le", "-ac", str(ch), "-ar", str(sample_rate), "-"],
                           capture_output=True, timeout=600)
        if p.returncode != 0:
            raise AudioDecodeError("audio.problem.decode_failed")
        data = np.frombuffer(p.stdout, dtype="<f4").reshape(-1, ch).copy()
    if not np.all(np.isfinite(data)):
        raise AudioDecodeError("audio.problem.decode_failed")
    return np.ascontiguousarray(data)
