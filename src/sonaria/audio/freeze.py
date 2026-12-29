"""트랙 프리즈. 녹음해 두는 소리는 악기와 인서트 이펙터(이펙터 자동화 포함)까지다. 음량, 팬, 뮤트, 솔로, 센드, 출력과
그 자동화는 그대로 실시간으로 남는다.

녹음한 뒤 원본이 바뀌었거나 파일이 없으면 원본으로 재생한다. 그래서 낡은 소리가 조용히 쓰이는 일이 없다.

반복 재생에서는 녹음한 소리가 반복 끝에서 끊기고, 반복 앞의 음이 남긴 울림이 되감을 때마다 다시 들린다. 그래서 반복의 시작이나 끝에
소리가 걸쳐 있으면 그 트랙은 반복을 켠 동안 원본으로 재생한다.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from pathlib import Path

from ..model.entities import ChannelStrip, Clip, Master
from ..model.timebase import PPQ, TempoMap

QUIET = 1e-5       # -100 dBFS. 이보다 작으면 소리가 없다고 본다
_seen: dict[tuple, str] = {}    # (경로, 크기, 시각) → sha256
_quiet: dict[tuple, bool] = {}  # (sha256, 시작, 끝) → 조용한가


def _sha(path: Path) -> str:
    st = path.stat()
    k = (str(path), st.st_size, st.st_mtime_ns)
    if k not in _seen:
        with open(path, "rb") as f:
            _seen[k] = hashlib.file_digest(f, "sha256").hexdigest()
    return _seen[k]


def _fx_lane(a, tid) -> bool:
    return a.track_id == tid and a.parameter.startswith("fx:")


def freeze_key(src, tid: str, root: Path | None, search_dirs=None) -> str:
    """녹음에 들어간 것들의 지문."""
    from .compile import library_search_dirs, resolve_instrument_path

    t = src.tracks[tid]
    clips = sorted((c for c in src.clips.values() if c.track_id == tid), key=lambda c: c.id)
    ids = {c.id for c in clips}
    notes = sorted((n for n in src.notes.values() if n.clip_id in ids), key=lambda n: n.id)
    m, inst = src.mix.get(tid), src.instruments.get(t.instrument_id) if t.instrument_id else None
    fx = m.insert_effects if m else ()
    j = [1, t.kind, src.timing.sample_rate, [p.model_dump() for p in src.timing.tempo], [c.model_dump(exclude={"name"}) for c in clips],
         [n.model_dump(exclude={"protected"}) for n in notes], [src.expressions[n.id].model_dump() for n in notes if n.id in src.expressions],
         inst.model_dump() if inst else None, [f.model_dump() for f in fx],
         sorted((a.model_dump(exclude={"id"}) for a in src.automation.values() if _fx_lane(a, tid)), key=lambda d: d["parameter"]),
         [src.assets[a].sha256 for a in [*(c.asset_id for c in clips), *(f.asset_id for f in fx)] if a in src.assets]]
    if inst is not None and inst.engine not in ("synth", "testpulse"):
        p = resolve_instrument_path(inst, root, search_dirs if search_dirs is not None else library_search_dirs())
        st = p.stat() if p else None
        j.append([st.st_size, st.st_mtime_ns] if st else None)
    return hashlib.sha256(json.dumps(j, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def state(src, tid: str, root: Path | None, search_dirs=None) -> str:
    """none, ok, missing(파일이 없거나 바뀜), stale(원본이 바뀜)."""
    fr = src.tracks[tid].freeze
    if fr is None:
        return "none"
    a = src.assets.get(fr.asset_id)
    try:
        if a is None or root is None or _sha(root / a.path) != a.sha256:
            return "missing"
    except OSError:
        return "missing"
    return "ok" if freeze_key(src, tid, root, search_dirs) == fr.key else "stale"


def _is_quiet(path: Path, sha: str, start: int, stop: int) -> bool:
    import numpy as np
    import soundfile as sf

    k = (sha, start, stop)
    if k not in _quiet:
        with sf.SoundFile(str(path)) as f:
            start, stop = max(0, start), min(stop, f.frames)
            if start < stop:
                f.seek(start)
            x = f.read(stop - start, dtype="float32") if start < stop else np.zeros(0, np.float32)
        _quiet[k] = not x.size or float(np.abs(x).max()) < QUIET
    return _quiet[k]


def crosses_loop(src, tid: str, root: Path, tm: TempoMap) -> bool:
    """녹음한 소리가 반복 구간의 시작이나 끝에 걸쳐 있는가. 메아리 사이의 조용한 틈보다 길게 본다."""
    from .render import _echo_gap

    a = src.assets[src.tracks[tid].freeze.asset_id]
    n = int(max(0.5, _echo_gap(solo_view(src, tid))) * src.timing.sample_rate)
    s, e = tm.tick_to_sample(src.loop.start_tick), tm.tick_to_sample(src.loop.end_tick)
    return not (_is_quiet(root / a.path, a.sha256, s - n, s) and _is_quiet(root / a.path, a.sha256, e, e + n))


def frozen_view(src, root: Path | None, search_dirs=None, use: bool = True, looping: bool = False):
    """(재생에 쓸 스냅샷, {트랙: 상태}). 프리즈가 살아 있는 트랙을 오디오 트랙으로 바꿔 놓는다. 이펙터를 빼므로 두 번 걸리지 않는다.
    looping이면 반복 경계에 소리가 걸친 트랙은 원본으로 두고 상태를 loop로 적는다."""
    marks = [t for t in src.tracks.values() if t.freeze is not None]
    if not marks:
        return src, {}
    states = {t.id: state(src, t.id, root, search_dirs) for t in marks}
    tm = TempoMap(list(src.timing.tempo), src.timing.sample_rate, PPQ)
    if looping and src.loop is not None:
        states = {t: "loop" if s == "ok" and crosses_loop(src, t, root, tm) else s for t, s in states.items()}
    ok = {t for t, s in states.items() if s == "ok" and use}
    if not ok:
        return src, states
    import soundfile as sf

    clips = {k: c for k, c in src.clips.items() if c.track_id not in ok}
    tracks, mix = dict(src.tracks), dict(src.mix)
    for tid in ok:
        aid = tracks[tid].freeze.asset_id
        info = sf.info(str(root / src.assets[aid].path))
        clips[f"freeze-{tid}"] = Clip(id=f"freeze-{tid}", track_id=tid, start_tick=0, length_tick=tm.seconds_to_tick(info.frames / info.samplerate) + 1, asset_id=aid)
        tracks[tid] = tracks[tid].model_copy(update={"kind": "audio", "freeze": None})
        if tid in mix:
            mix[tid] = mix[tid].model_copy(update={"insert_effects": ()})
    lanes = {k: a for k, a in src.automation.items() if not (a.track_id in ok and a.parameter.startswith("fx:"))}
    return replace(src, tracks=tracks, clips=clips, mix=mix, automation=lanes), states


def solo_view(src, tid: str):
    """프리즈할 소리만 남긴 스냅샷: 이 트랙 하나, 페이더 0 dB, 마스터는 비움."""
    strip = src.mix.get(tid)
    keep = ChannelStrip(track_id=tid, insert_effects=strip.insert_effects if strip else ())
    return replace(src, track_order=(tid,), tracks={tid: src.tracks[tid].model_copy(update={"freeze": None})},
                   clips={k: c for k, c in src.clips.items() if c.track_id == tid}, mix={tid: keep}, master=Master(), loop=None,
                   automation={k: a for k, a in src.automation.items() if _fx_lane(a, tid)})


def render_freeze(module, src, tid: str, root: Path, *, cancel=None, progress=None, **dirs):
    """(자산, 지문, 렌더 결과). 취소·실패면 자산이 None이고 파일이 남지 않는다."""
    import tempfile

    from ..model.entities import Asset, new_id
    from .render import RenderSettings, render_project

    key = freeze_key(src, tid, root, dirs.get("search_dirs"))
    (root / "assets").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".freeze-", dir=root / "assets") as d:
        f = Path(d) / "x.wav"
        r = render_project(module, solo_view(src, tid), root, RenderSettings(path=f, bit_depth=32, sample_rate=int(src.timing.sample_rate), tail_max_s=30.0, tail_hold_s=1.0),
                           progress=progress, cancel=cancel, **dirs)
        if not f.exists() or r.problems or r.missing_samples:
            return None, key, r
        sha = _sha(f)
        out = root / "assets" / f"freeze-{sha[:24]}.wav"
        f.replace(out)
    return Asset(id=new_id(), path=f"assets/{out.name}", kind="audio", sha256=sha, size=out.stat().st_size), key, r
