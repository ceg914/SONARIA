"""오프라인 렌더(내보내기). 실시간 재생과 같은 변환(compile.py)과 같은 엔진 process()를 쓴다.

- 표준 품질: 실시간과 같은 보간 품질(sfizz 실시간 품질 2). 고품질: sfizz 오프라인 기본 품질(10). (STEP 1 결정)
- 형식: WAV 16/24/32f, FLAC 16/24(soundfile), MP3·OGG(FFmpeg 실행 파일). 16비트는 TPDF 디더를 넣는다.
- 범위: 프로젝트 전체 / 선택 / 반복 구간. 범위 끝에서 보유 음을 해제하고, 출력이 -90 dBFS 아래로 0.5초 이어질 때까지
  꼬리를 렌더한다(최대 꼬리 길이에서 멈추면 결과에 적는다).
- 안전한 쓰기: 같은 폴더의 임시 파일에 쓰고, 모두 끝나고 검사를 통과해야 최종 이름으로 바꾼다(os.replace).
  취소·오류·NaN/Inf가 있으면 임시 파일을 지우고 최종 파일을 만들지 않는다. 같은 이름의 기존 파일은 성공 전까지 그대로다.
- 소리가 빠졌을 수 있으면 done이라고 하지 않는다(AD-42). 렌더 중에 샘플을 못 읽으면 실패로 끝내고 파일을 만들지 않는다.
  처음부터 없는 샘플·못 불러온 트랙은 경고로 알린다. 음이 있는 트랙을 하나도 못 불러오면 실패다.
- 음압 정규화·마스터링은 STEP 8 범위다.
"""
from __future__ import annotations

import errno
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Literal

import numpy as np

from .freeze import frozen_view
from . import compile as C

FORMATS = ("wav", "flac", "mp3", "ogg")
SUBTYPES = {("wav", 16): "PCM_16", ("wav", 24): "PCM_24", ("wav", 32): "FLOAT", ("flac", 16): "PCM_16", ("flac", 24): "PCM_24"}
CHUNK_S = 1.0


@dataclass
class RenderSettings:
    path: Path
    format: Literal["wav", "flac", "mp3", "ogg"] = "wav"
    bit_depth: int = 24
    sample_rate: int = 48000
    quality: Literal["standard", "high"] = "standard"
    range: Literal["project", "selection", "loop"] = "project"
    start_tick: int = 0
    end_tick: int | None = None
    stems: bool = False
    tail_max_s: float = 10.0
    tail_threshold_db: float = -90.0
    tail_hold_s: float = 0.5
    use_freeze: bool = True       # 고품질 내보내기는 프리즈를 쓰지 않고 원본을 다시 렌더한다
    include_metronome: bool = False
    mp3_bitrate_k: int = 256
    ogg_quality: int = 6
    block: int = 512
    worker_threads: int = 0       # 0 = 자동
    dither_seed: int = 1


@dataclass
class RenderResult:
    status: Literal["done", "done_with_warnings", "cancelled", "failed"]
    files: list[Path] = field(default_factory=list)
    error_key: str = ""
    error_detail: str = ""
    warnings: list[str] = field(default_factory=list)
    peak_dbfs: float = -144.0
    clipped_samples: int = 0
    non_finite_samples: int = 0
    frames: int = 0
    range_frames: int = 0
    tail_frames: int = 0
    tail_hit_max: bool = False
    elapsed_s: float = 0.0
    problems: list = field(default_factory=list)
    reduction_db: dict = field(default_factory=dict)     # 마스터 효과 인스턴스 → 가장 크게 줄인 양(dB)
    missing_samples: list = field(default_factory=list)  # (트랙 ID, 트랙 이름, 못 읽은 파일 수, 그중 하나)


class RenderError(Exception):
    def __init__(self, key: str, detail: str = ""):
        super().__init__(key)
        self.key = key
        self.detail = detail


def ffmpeg_path() -> str | None:
    return shutil.which("ffmpeg")


def _safe_name(s: str) -> str:
    s = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", s).strip(" .")
    return s[:80] or "track"


def _db(x: float) -> float:
    return 20.0 * np.log10(x) if x > 0 else -144.0


class _Writer:
    """한 파일의 임시 쓰기. WAV/FLAC은 바로, MP3/OGG는 임시 float WAV를 쓴 뒤 FFmpeg로 변환한다."""

    def __init__(self, final: Path, s: RenderSettings, channels: int = 2):
        import soundfile as sf

        self.final = final
        self.s = s
        tag = uuid.uuid4().hex[:8]
        self.tmp = final.parent / f".{final.name}.{tag}.part"
        self.wav_tmp = self.tmp if s.format in ("wav", "flac") else final.parent / f".{final.name}.{tag}.wav.part"
        if s.format in ("wav", "flac"):
            subtype = SUBTYPES[(s.format, s.bit_depth)]
            fmt = "WAV" if s.format == "wav" else "FLAC"
        else:
            subtype, fmt = "FLOAT", "WAV"
        self.f = sf.SoundFile(str(self.wav_tmp), "w", samplerate=s.sample_rate, channels=channels, subtype=subtype,
                              format=fmt)
        self.rng = np.random.default_rng(s.dither_seed)
        self.tpdf = s.format in ("wav", "flac") and s.bit_depth == 16

    def write(self, x: np.ndarray) -> None:
        if self.tpdf:  # 16비트: ±1 LSB TPDF 디더(두 균일 분포의 합)
            lsb = 1.0 / 32768.0
            d = (self.rng.random(x.shape, dtype=np.float32) - self.rng.random(x.shape, dtype=np.float32)) * lsb
            x = x + d
        self.f.write(x)

    def finish(self) -> Path:
        """닫고, (필요하면 FFmpeg로 변환하고) 디스크에 반영한 임시 파일 경로를 돌려준다. 이름 바꾸기는 commit에서."""
        self.f.close()
        if self.s.format in ("mp3", "ogg"):
            ff = ffmpeg_path()
            if ff is None:
                raise RenderError("render.error.ffmpeg_missing")
            codec = ["-c:a", "libmp3lame", "-b:a", f"{self.s.mp3_bitrate_k}k", "-f", "mp3"] if self.s.format == "mp3" \
                else ["-c:a", "libvorbis", "-q:a", str(self.s.ogg_quality), "-f", "ogg"]
            p = subprocess.run([ff, "-v", "error", "-y", "-i", str(self.wav_tmp), *codec, str(self.tmp)],
                               capture_output=True, text=True, timeout=3600)
            _unlink(self.wav_tmp)
            if p.returncode != 0:
                raise RenderError("render.error.encode", (p.stderr or "")[-300:])
        with open(self.tmp, "rb+") as fh:
            os.fsync(fh.fileno())
        return self.tmp

    def abort(self) -> None:
        try:
            self.f.close()
        except Exception:  # noqa: BLE001
            pass
        _unlink(self.wav_tmp)
        _unlink(self.tmp)


def _unlink(p: Path) -> None:
    try:
        p.unlink()
    except FileNotFoundError:
        pass
    except OSError:
        pass


def check_encoder(fmt: str) -> None:
    """MP3·OGG 인코더 확인. FFmpeg가 없거나 인코더가 빠져 있으면 RenderError."""
    if fmt not in ("mp3", "ogg"):
        return
    ff = ffmpeg_path()
    if ff is None:
        raise RenderError("render.error.ffmpeg_missing")
    p = subprocess.run([ff, "-v", "error", "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=60)
    need = "libmp3lame" if fmt == "mp3" else "libvorbis"
    if need not in p.stdout:
        raise RenderError("render.error.encoder_missing", need)


def resolve_range(src, s: RenderSettings) -> tuple[int, int]:
    if s.range == "project":
        return 0, C.song_end_tick(src)
    if s.range == "loop":
        if src.loop is None:
            raise RenderError("render.error.no_loop")
        return src.loop.start_tick, src.loop.end_tick
    if s.end_tick is None or s.end_tick <= s.start_tick:
        raise RenderError("render.error.range")
    return int(s.start_tick), int(s.end_tick)


def build_render_engine(module, src, root: Path | None, s: RenderSettings, *, search_dirs=None, profile_dirs=None,
                        default_spec="auto"):
    """내보내기 전용 엔진(재생 엔진과 별도). 반환: (엔진, {트랙 ID: 엔진 트랙}, 이름, 문제 목록)."""
    from .service import AudioDecodeError

    e = module.Engine(float(s.sample_rate), 4096, 960)
    threads = s.worker_threads or max(1, min(4, os.cpu_count() or 1))
    if threads > 1:
        e.set_worker_threads(threads)
    ix = C.Index(src)
    plan = C.plan_tracks(src, root, search_dirs=search_dirs if search_dirs is not None else C.library_search_dirs(),
                         profile_dirs=profile_dirs or [], default_spec=default_spec,
                         available=list(module.available_backends()), sample_rate=s.sample_rate, index=ix)
    track_index, names, problems = {}, {}, []

    def put_ir(fx, eid):
        if fx.asset_id is not None:
            try:
                e.set_effect_resource(eid, fx.instance_id, C.load_ir(src, root, fx.asset_id, s.sample_rate))
            except AudioDecodeError as ex:
                problems.append(("", ex.key, src.assets[fx.asset_id].path if fx.asset_id in src.assets else fx.asset_id))
    for tp in plan.tracks:
        if tp.spec is None:
            if tp.has_notes:
                problems.append((tp.track_id, tp.problem, tp.problem_detail))
            continue
        if not tp.has_notes:
            continue
        sp = tp.spec
        try:
            eid = e.add_track(tp.name, sp.kind, sp.path, sp.bank, sp.program, sp.polyphony, True, s.quality)
        except Exception as ex:  # noqa: BLE001
            problems.append((tp.track_id, "audio.problem.load_failed", str(ex)[:200]))
            continue
        track_index[tp.track_id] = eid
        names[tp.track_id] = tp.name
        if tp.compensation:
            e.set_track_compensation(eid, tp.compensation, True, -1)
    e.set_tempo_map([(p.tick, p.bpm) for p in src.timing.tempo])
    evs = C.compile_note_events(src, track_index, ix)
    if s.include_metronome:
        click = e.add_track("click", "click")
        e.set_metronome(click, True)
        evs = evs.concat(C.metronome_events(src, click, C.song_end_tick(src) + 3840))
    e.set_events_arrays(*evs.cols())
    # 오디오 클립
    from .service import load_audio_file
    ids, nxt = {}, 1
    for c in src.clips.values():
        if c.asset_id is None or c.track_id not in track_index or c.asset_id in ids:
            continue
        a = src.assets.get(c.asset_id)
        if a is None or root is None:
            problems.append(("", "audio.problem.asset_missing", a.path if a else c.asset_id))
            continue
        try:
            e.load_audio_buffer(nxt, load_audio_file(root / a.path, s.sample_rate))
        except (AudioDecodeError, OSError) as ex:
            problems.append(("", getattr(ex, "key", "audio.problem.asset_missing"), a.path))
            continue
        ids[c.asset_id] = nxt
        nxt += 1
    e.set_audio_regions(C.audio_regions(src, track_index, ids, s.sample_rate))
    e.set_automation(C.automation_specs(src, track_index))
    for tid, m in C.mix_states(src).items():
        if tid in track_index:
            eid = track_index[tid]
            e.set_track_gain_db(eid, float(m.gain_db))
            e.set_track_pan(eid, float(m.pan))
            e.set_track_mute(eid, bool(m.mute))
    e.set_routing(C.routes(src, track_index))
    e.set_master_gain_db(float(src.master.gain_db))
    # STEP 2 ADDENDUM: 렌더 전용 엔진은 매번 새로 만들어지므로(캐시·diff 없음) 체인을 그대로 한 번에 민다.
    # 트랙 인서트가 비어 있지 않으면 실시간과 같은 결과가 나와야 하고(S2A-11), 마스터 인서트가 있으면
    # stem 합과 마스터가 다를 수 있다(12.1 stem 정책, S2A-16).
    for tid, strip in src.mix.items():
        if tid not in track_index or not strip.insert_effects:
            continue
        eid = track_index[tid]
        e.set_track_effect_chain(eid, [(fx.type_id, fx.instance_id) for fx in strip.insert_effects])
        for fx in strip.insert_effects:
            for name, value in fx.params.items():
                e.set_track_effect_param(eid, fx.instance_id, name, float(value))
            e.set_track_effect_enabled(eid, fx.instance_id, fx.enabled)
            put_ir(fx, eid)
    if src.master.insert_effects:
        e.set_master_effect_chain([(fx.type_id, fx.instance_id) for fx in src.master.insert_effects])
        for fx in src.master.insert_effects:
            for name, value in fx.params.items():
                e.set_master_effect_param(fx.instance_id, name, float(value))
            e.set_master_effect_enabled(fx.instance_id, fx.enabled)
            put_ir(fx, -1)
    return e, track_index, names, problems


def _echo_gap(src) -> float:
    """메아리 사이의 가장 긴 조용한 시간(초). 이보다 짧게 기다리면 다음 메아리가 잘린다."""
    gap = 0.0
    for m in (*src.mix.values(), src.master):
        for fx in m.insert_effects:
            if fx.enabled and fx.type_id == "builtin.delay":
                auto = [p.value for a in src.automation.values() if a.parameter == f"fx:{fx.instance_id}:time_ms" for p in a.points]
                gap = max(gap, *auto, fx.params.get("time_ms", 375.0))
    return gap / 1000.0 + 0.2 if gap else 0.0


def _check_samples_read(e) -> None:
    """렌더 중에 샘플 파일을 끝까지 읽지 못했으면 멈춘다. 그대로 두면 소리가 빠진 파일이 성공으로 저장된다."""
    for t in e.tracks():
        if t["sample_failures"]["unread"]:
            raise RenderError("render.error.sample_read", f"{t['name']}: {t['sample_failures']['file']}")


def render_project(module, src, root: Path | None, s: RenderSettings, *,
                   progress: Callable[[float], None] | None = None, cancel: threading.Event | None = None,
                   fault: Callable[[int], None] | None = None, search_dirs=None, profile_dirs=None,
                   default_spec="auto", meter=None) -> RenderResult:
    """렌더를 끝까지 하거나(성공), 취소·오류로 멈춘다. 실패한 경우 어떤 최종 파일도 만들지 않는다."""
    t0 = time.perf_counter()
    progress = progress or (lambda f: None)
    if s.format not in FORMATS:
        return RenderResult("failed", error_key="render.error.format", error_detail=s.format)
    if s.format in ("wav", "flac") and (s.format, s.bit_depth) not in SUBTYPES:
        return RenderResult("failed", error_key="render.error.bit_depth", error_detail=str(s.bit_depth))
    writers: list[_Writer] = []
    e = None
    try:
        check_encoder(s.format)
        a, b = resolve_range(src, s)
        # 프리즈한 소리는 정지와 함께 끊긴다. 곡 전체를 뽑을 때는 녹음의 끝까지 재생해 잔향을 살리고, 구간만 뽑을 때는 원본을 쓴다
        if s.range == "project":
            view = frozen_view(src, root, search_dirs, s.use_freeze and s.quality == "standard")[0]
            if view is not src:
                src, b = view, max(b, C.song_end_tick(view))
        final = Path(s.path)
        if not final.parent.is_dir():
            raise RenderError("render.error.folder", str(final.parent))
        e, track_index, names, problems = build_render_engine(module, src, root, s, search_dirs=search_dirs,
                                                             profile_dirs=profile_dirs, default_spec=default_spec)
        lost = {detail for tid, _, detail in problems if not tid}  # 못 불러온 오디오 파일
        audible = [tid for tid in track_index if src.tracks[tid].kind != "audio" or any(
            c.track_id == tid and c.asset_id in src.assets and src.assets[c.asset_id].path not in lost for c in src.clips.values())]
        if problems and not audible:
            raise RenderError("render.error.no_tracks", str(len(problems)))
        tm = C.TempoMap(list(src.timing.tempo), s.sample_rate, C.PPQ)
        s0, s1 = tm.tick_to_sample(a), tm.tick_to_sample(b)
        total = max(0, s1 - s0)
        stem_tids = [tid for tid in src.track_order if tid in track_index] if s.stems else []
        stem_ids = [track_index[t] for t in stem_tids]
        writers.append(_Writer(final, s))
        stem_finals = []
        if s.stems:
            for tid in stem_tids:
                p = final.with_name(f"{final.stem}_{_safe_name(names[tid])}{final.suffix}")
                stem_finals.append(p)
                writers.append(_Writer(p, s))
        e.seek_sample(int(s0))
        e.play()
        # 이펙터 지연: 마스터는 전체 지연만큼, stem은 각자의 지연만큼 늦게 나온다. 앞을 버려 모두 곡 위치에 맞춘다
        late = [int(e.output_latency)] + [int(e.track_latency(i)) for i in stem_ids]
        skip = list(late)
        pre = int(e.preroll_samples)
        if pre > 0:
            e.render_chunk(pre, s.block, [])  # pre-roll(보정된 음이 시작 위치 전에 시작)은 버린다
        e.reset_stats()
        peak = 0.0
        clipped = 0
        chunk = int(CHUNK_S * s.sample_rate)
        done = 0
        k = 0
        written, budget = [0] * len(writers), 1 << 62
        est_total = total + int(s.tail_hold_s * s.sample_rate)

        def emit(master, stems):
            nonlocal peak, clipped, k
            pk = float(np.abs(master).max()) if master.size else 0.0
            peak = max(peak, pk)
            clipped += int(np.count_nonzero(np.abs(master) > 1.0))
            for i, (w, x) in enumerate(zip(writers, [master, *stems])):
                cut = min(skip[i], len(x))
                skip[i] -= cut
                x = x[cut:][:max(0, budget - written[i])]
                written[i] += len(x)
                w.write(x)
            if meter is not None:                     # audio/loudness.py의 LoudnessMeter
                lv = e.meters()
                meter.add(lv["loudness_blocks"], lv["true_peak"])
            if fault is not None:
                fault(k)
            k += 1

        while done < total:
            if cancel is not None and cancel.is_set():
                raise _Cancelled()
            n = min(chunk, total - done)
            master, stems = e.render_chunk(n, s.block, stem_ids)
            emit(master, stems)
            _check_samples_read(e)
            done += n
            progress(min(0.99, done / max(1, est_total)))
        # 범위 끝: 보유 음 해제 후 꼬리
        e.stop()
        thr = 10.0 ** (s.tail_threshold_db / 20.0)
        hold = int(max(s.tail_hold_s, _echo_gap(src)) * s.sample_rate)
        tail_max = int(s.tail_max_s * s.sample_rate)
        tail = quiet = 0
        step = max(s.block, int(0.1 * s.sample_rate))
        while tail < tail_max and quiet < hold:
            if cancel is not None and cancel.is_set():
                raise _Cancelled()
            n = min(step, tail_max - tail)
            master, stems = e.render_chunk(n, s.block, stem_ids)
            emit(master, stems)
            # 조용한 구간 길이: 블록 끝에서부터 거꾸로 센다
            loud = np.flatnonzero(np.abs(master).max(axis=1) >= thr)
            quiet = (quiet + n) if loud.size == 0 else (n - 1 - int(loud[-1]))
            tail += n
            progress(min(0.99, (total + tail) / max(1, total + tail + max(0, hold - quiet))))
        budget = total + tail
        while late[0] and written[0] < budget:             # 지연만큼 더 돌려 끝을 채운다
            emit(*e.render_chunk(min(step, budget - written[0] + skip[0]), s.block, stem_ids))
        _check_samples_read(e)
        st = e.stats()
        nonfinite = int(st["non_finite_samples"])
        if nonfinite > 0:
            raise RenderError("render.error.non_finite", str(nonfinite))
        tmps = [w.finish() for w in writers]
        finals = [final] + stem_finals
        for tmp, fin in zip(tmps, finals):
            os.replace(tmp, fin)
        writers = []
        reduction = {fx.instance_id: float(e.take_reduction(-1, fx.instance_id)) for fx in src.master.insert_effects if fx.enabled}
        warnings = []
        if clipped > 0:
            warnings.append("render.warn.clipped")
        if problems:
            warnings.append("render.warn.problems")
        tid_of = {eid: tid for tid, eid in track_index.items()}
        states = [(tid_of.get(t["id"], ""), t["name"], t["sample_failures"]) for t in e.tracks()]
        missing = [(tid, name, f["missing"], f["file"]) for tid, name, f in states if f["missing"]]
        if missing:
            warnings.append("render.warn.missing_samples")
        progress(1.0)
        return RenderResult("done_with_warnings" if warnings else "done", finals, warnings=warnings,
                            peak_dbfs=round(_db(peak), 2), clipped_samples=clipped, non_finite_samples=nonfinite,
                            frames=total + tail, range_frames=total, tail_frames=tail, tail_hit_max=quiet < hold,
                            elapsed_s=time.perf_counter() - t0, problems=problems, missing_samples=missing, reduction_db=reduction)
    except _Cancelled:
        return RenderResult("cancelled", elapsed_s=time.perf_counter() - t0)
    except RenderError as ex:
        return RenderResult("failed", error_key=ex.key, error_detail=ex.detail, elapsed_s=time.perf_counter() - t0)
    except OSError as ex:
        key = "render.error.disk_full" if ex.errno in (errno.ENOSPC, errno.EFBIG) else (
            "render.error.permission" if ex.errno in (errno.EACCES, errno.EPERM) else "render.error.write")
        return RenderResult("failed", error_key=key, error_detail=str(ex)[:200], elapsed_s=time.perf_counter() - t0)
    except RuntimeError as ex:  # soundfile(libsndfile) 쓰기 오류 등
        msg = str(ex)
        key = "render.error.write"
        if "No space" in msg or "File too large" in msg:
            key = "render.error.disk_full"
        elif "Permission" in msg or "permission" in msg:
            key = "render.error.permission"
        return RenderResult("failed", error_key=key, error_detail=msg[:200], elapsed_s=time.perf_counter() - t0)
    finally:
        for w in writers:
            w.abort()
        if e is not None:
            e.shutdown()


class _Cancelled(Exception):
    pass
