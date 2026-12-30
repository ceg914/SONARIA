"""게임 음악 내보내기(STEP 10): 반복 구간, 구간 전환, 층, 메타데이터.

좌표: 모든 위치는 샘플이고 끝은 포함하지 않는다. 구간 파일의 0번 샘플이 구간의 시작 tick이다.
- 한 번 듣는 구간: 본문 뒤에 울림이 이어진다. body 뒤는 다음 구간과 겹쳐 재생할 몫이다.
- 반복 구간: 실제로 여러 번 돌려 앞 바퀴의 울림이 든 바퀴를 쓴다(순환 잔향). 파일은 [첫 바퀴][반복 바퀴]이고 반복 위치는 둘째 바퀴다.
  처음 들어갈 때는 앞선 울림이 없는 첫 바퀴를, 그 뒤로는 둘째 바퀴를 반복한다. 빠져나갈 때의 울림은 _tail 파일에 따로 있다.
- 층: 층마다 다른 트랙을 뮤트하고 따로 렌더한다. 리턴의 울림도 그 층 몫만 들어간다. 마스터의 이펙터는 비선형일 수 있어 층에는 걸지 않는다(이득만 건다).
"""
from __future__ import annotations

import bisect
import json
import os
import shutil
import struct
import threading
import uuid
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np

from ..model.entities import ChannelStrip, GameLayer
from . import compile as C
from .render import RenderError, RenderSettings, _Cancelled, _check_samples_read, _echo_gap, _safe_name, _Writer, build_render_engine

FORMAT = "sonaria.game"
MAX_PASSES = 4
CLOSE = 1e-4        # 두 바퀴의 차이가 이보다 작으면(-80 dB) 같다고 본다
SEAM_S = 0.02       # 바퀴마다 소리가 달라지는 이펙터(변조)가 있을 때 이음매를 섞는 길이
CUT_MS = 5          # 구간 가운데서 끊을 때 클릭을 막는 가장 짧은 페이드
BLOCK = 512


@dataclass
class GameSettings:
    folder: Path                # 이 폴더 안에 파일을 쓴다. 없으면 만든다
    format: str = "wav"         # wav, flac. 손실 압축은 앞뒤에 빈 샘플이 붙을 수 있어 받지 않는다
    bit_depth: int = 24
    sample_rate: int = 48000
    layers: bool = True
    previews: bool = False      # 전환 규칙대로 이어 붙인 확인용 파일
    tail_max_s: float = 10.0


@dataclass
class GameResult:
    status: str
    files: list[Path] = field(default_factory=list)
    meta: dict = field(default_factory=dict)
    warnings: list[tuple[str, dict]] = field(default_factory=list)
    error_key: str = ""
    error_detail: str = ""


def _quiet_tail(x: np.ndarray, thr: float) -> int:
    loud = np.flatnonzero(np.abs(x).max(axis=1) >= thr)
    return len(x) if loud.size == 0 else len(x) - 1 - int(loud[-1])


class _Player:
    """내보내기 엔진 하나를 구간마다 다시 쓴다. 돌려주는 배열은 지연을 빼고 곡 위치에 맞춘 것이다."""

    def __init__(self, module, src, root, s: GameSettings, cancel, tick, dirs):
        rs = RenderSettings(path=s.folder / "x.wav", sample_rate=s.sample_rate)
        self.e, self.index, _, self.problems = build_render_engine(module, src, root, rs, **dirs)
        self.src, self.s, self.cancel, self.tick = src, s, cancel, tick
        self.late = int(self.e.output_latency)

    def _run(self, n: int) -> np.ndarray:
        out, step = [], self.s.sample_rate // 2
        while n > 0:
            if self.cancel is not None and self.cancel.is_set():
                raise _Cancelled()
            k = min(step, n)
            out.append(np.array(self.e.render_chunk(k, BLOCK, [])[0], dtype=np.float32))
            _check_samples_read(self.e)
            self.tick(k)
            n -= k
        return np.concatenate(out) if out else np.zeros((0, 2), np.float32)

    def _start(self, at: int, loop=None) -> None:
        e = self.e
        e.stop()
        e.panic()
        gap = max(0.5, _echo_gap(self.src))
        left = int(30 * self.s.sample_rate)
        while left > 0:                     # 앞 구간의 울림을 비우고, 믹서 값이 자리 잡게 한다(TD-93)
            x = self._run(int(gap * self.s.sample_rate))
            left -= len(x)
            if np.abs(x).max() < 1e-7:
                break
        e.set_loop_ticks(*(loop or (0, 0)), loop is not None)
        e.seek_sample(int(at))
        e.play()
        if (pre := int(e.preroll_samples)) > 0:
            e.render_chunk(pre, BLOCK, [])

    def _tail(self) -> np.ndarray:
        self.e.stop()
        self.e.set_loop_ticks(0, 0, False)
        hold, out, n = int(max(0.5, _echo_gap(self.src)) * self.s.sample_rate), [], 0
        while n < self.s.tail_max_s * self.s.sample_rate:
            out.append(self._run(self.s.sample_rate // 4))
            n += len(out[-1])
            if n >= hold and _quiet_tail(np.concatenate(out[-(hold // len(out[-1]) + 1):]), 10 ** -4.5) >= hold:
                break
        return np.concatenate(out)

    def once(self, a: int, b: int) -> np.ndarray:
        """본문 뒤에 울림이 붙은 소리."""
        self._start(a)
        x = np.concatenate([self._run(b - a), self._tail(), self._run(self.late)])
        return x[self.late:]

    def loop(self, a: int, b: int, ticks) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict]:
        """(첫 바퀴, 반복 바퀴, 빠져나갈 때의 울림, 점검). 이웃한 두 바퀴가 같아질 때까지 돌린다."""
        n, late = b - a, self.late
        self._start(a, ticks)
        x = self._run(2 * n)
        k, diff = 2, 1.0
        while k < 3 or (diff >= CLOSE and k < MAX_PASSES):
            x = np.concatenate([x, self._run(n)])
            k += 1
            y = x[late:]                        # 마지막 바퀴는 지연만큼 덜 나와 있다
            m = len(y) - (k - 1) * n
            diff = float(np.abs(y[(k - 1) * n:] - y[(k - 2) * n:(k - 2) * n + m]).max()) if m > 0 else 1.0
        # 엔진이 바퀴의 끝에 정확히 있을 때 멈춘다. 다음 바퀴의 소리가 울림에 섞이지 않는다
        y = np.concatenate([x, self._tail(), self._run(late)])[late:]
        first, before, body, tail = y[:n], y[(k - 2) * n:(k - 1) * n], y[(k - 1) * n:k * n].copy(), y[k * n:]
        diff = float(np.abs(body - before).max())
        steady = diff < CLOSE
        if not steady:      # 이음매: 반복 바퀴의 끝을 그 바퀴 앞에 실제로 있던 소리로 옮겨 간다
            f = min(int(SEAM_S * self.s.sample_rate), n)
            w = np.linspace(0.0, 1.0, f, dtype=np.float32)[:, None]
            body[n - f:] = body[n - f:] * (1 - w) + before[n - f:] * w
        return first, body, tail, {"steady": steady, "lap_difference": round(diff, 6), "laps": k}

    def close(self) -> None:
        self.e.shutdown()


def layer_view(src, tracks: set[str] | None):
    """층 하나만 들리는 스냅샷. None이면 전체. 솔로는 내보내기에 쓰지 않는다."""
    mix = dict(src.mix)
    for tid, t in src.tracks.items():
        m = mix.get(tid) or ChannelStrip(track_id=tid)
        off = tracks is not None and t.kind not in ("group", "return") and tid not in tracks
        mix[tid] = m.model_copy(update={"solo": False, "mute": m.mute or off})
    master = src.master if tracks is None else src.master.model_copy(update={"insert_effects": ()})
    return replace(src, mix=mix, master=master)


def full_layers(src) -> list[GameLayer]:
    """문서의 층에, 어디에도 없는 트랙을 모은 나머지 층을 더한다. 지워진 트랙은 뺀다."""
    out = [y.model_copy(update={"tracks": tuple(t for t in y.tracks if t in src.tracks)}) for y in src.extensions.game.layers]
    used = {t for y in out for t in y.tracks}
    rest = tuple(t for t in src.track_order if t not in used and src.tracks[t].kind not in ("group", "return"))
    out = [y for y in out if y.tracks]
    if rest and out:
        name = "rest"
        while name in {y.name for y in out}:
            name += "_"
        out.append(GameLayer(name=name, tracks=rest))
    return out


def sync_points(src, tm, seg, sync: str) -> list[int]:
    """구간 안에서 넘어갈 수 있는 위치(구간 시작 기준 샘플). 구간의 끝은 항상 들어간다."""
    s0, s1 = tm.tick_to_sample(seg.start_tick), tm.tick_to_sample(seg.end_tick)
    pts = set()
    if sync in ("beat", "bar"):
        mm, bar = C.MeterMap(list(src.timing.meter)), 1
        while (t := mm.bar_start_tick(bar)) < seg.end_tick:
            p = mm.at(t)
            for k in range(p.numerator if sync == "beat" else 1):
                at = t + k * mm.ticks_per_beat(p)
                if seg.start_tick < at < seg.end_tick:
                    pts.add(tm.tick_to_sample(at) - s0)
            bar += 1
    return sorted(pts | {s1 - s0})


def exit_at(points: list[int], asked: int, length: int, looping: bool, now: bool) -> int:
    """asked에 전환을 청하면 실제로 넘어가는 위치. 반복 구간은 바퀴를 넘겨 센다."""
    if now:
        return asked if looping else min(asked, length)
    lap = asked // length if looping else 0
    i = bisect.bisect_left(points, asked - lap * length)
    if i == len(points):        # 한 번 듣는 구간이 이미 끝났다
        return length
    return lap * length + points[i]


def join(parts: dict, rule, asked: int, points: list[int], rate: int) -> tuple[np.ndarray, int]:
    """전환 규칙대로 이어 붙인 소리와 넘어간 위치. parts: 이름 → (첫 바퀴나 본문, 반복 바퀴나 None, 울림)."""
    first, body, tail = parts[rule.source]
    n = len(first)
    at = exit_at(points, asked, n, body is not None, rule.sync == "now")
    ends = at > 0 and at % n == 0
    laps = (at // n if ends else at // n + 1) - 1
    stream = np.concatenate([first, *([body] * laps if body is not None else []), tail])
    f = 0
    after = stream[at:]             # 구간의 끝에서 나오면 울림을 다 들려준다
    if not ends:                    # 가운데서 나오면 남은 소리를 줄이며 끊는다
        f = max(int(rule.fade_ms * rate / 1000), int(CUT_MS * rate / 1000))
        after = after[:f] * np.linspace(1, 0, len(after[:f]), dtype=np.float32)[:, None]
    follow = [parts[x] for x in (rule.via, rule.target) if x]
    out = np.zeros((at + sum(len(p[0]) for p in follow) + max(len(after), *(len(p[2]) for p in follow)), 2), np.float32)
    out[:at] = stream[:at]
    out[at:at + len(after)] += after
    pos = at
    for k, (a, _, t) in enumerate(follow):
        if k == 0 and rule.fade_ms and not ends:
            a = a.copy()
            m = min(f, len(a))
            a[:m] *= np.linspace(0, 1, m, dtype=np.float32)[:, None]
        out[pos:pos + len(a)] += a
        pos += len(a)
        out[pos:pos + len(t)] += t[: len(out) - pos]
    return out, at


def add_smpl(path: Path, rate: int, start: int, end: int) -> None:
    """WAV에 반복 위치(smpl 청크)를 적는다. 규격의 끝은 마지막으로 재생하는 샘플이라 1을 뺀다."""
    with open(path, "r+b") as f:
        if f.read(4) != b"RIFF":
            raise RenderError("render.error.write", path.name)
        body = struct.pack("<9I", 0, 0, round(1e9 / rate), 60, 0, 0, 0, 1, 0) + struct.pack("<6I", 0, 0, start, end - 1, 0, 0)
        f.seek(0, 2)
        if f.tell() % 2:
            f.write(b"\0")
        f.write(b"smpl" + struct.pack("<I", len(body)) + body)
        size = f.tell() - 8
        f.seek(4)
        f.write(struct.pack("<I", size))
        f.flush()
        os.fsync(f.fileno())


def export_game(module, src, root: Path | None, s: GameSettings, *, progress=None, cancel: threading.Event | None = None, **dirs) -> GameResult:
    """구간마다 전체 믹스와 층을 만들고 메타데이터를 쓴다. 취소하거나 실패하면 대상 폴더를 건드리지 않는다."""
    g = src.extensions.game
    res = GameResult("done")
    s.folder = Path(s.folder)
    stage = s.folder.parent / f".{s.folder.name}.{uuid.uuid4().hex[:8]}.part"
    player = None
    try:
        if s.format not in ("wav", "flac") or (s.format, s.bit_depth) not in (("wav", 16), ("wav", 24), ("wav", 32), ("flac", 16), ("flac", 24)):
            raise RenderError("render.error.format", s.format)
        if not g.segments:
            raise RenderError("error.game.no_segments")
        if not s.folder.parent.is_dir():
            raise RenderError("render.error.folder", str(s.folder.parent))
        stage.mkdir()
        tm = C.TempoMap(list(src.timing.tempo), s.sample_rate, C.PPQ)
        layers = full_layers(src) if s.layers else []
        views = [("", None), *((y.name, set(y.tracks)) for y in layers)]
        cue = _safe_name(g.cue_name or src.info.name)
        length = sum((4 if x.loop else 1) * (tm.tick_to_sample(x.end_tick) - tm.tick_to_sample(x.start_tick)) + 3 * s.sample_rate for x in g.segments) * len(views)
        done = [0]

        def tick(n):
            done[0] += n
            if progress is not None:
                progress(min(0.98, done[0] / max(1, length)))

        names: list[str] = []

        def write(name: str, *xs, loop=None) -> dict:
            base = name
            k = 2
            while name.casefold() in {x.casefold() for x in names}:     # 다듬은 이름이 겹칠 수 있다
                name, k = f"{base}_{k}", k + 1
            names.append(name)
            final = stage / f"{name}.{s.format}"
            w = _Writer(final, RenderSettings(path=final, format=s.format, bit_depth=s.bit_depth, sample_rate=s.sample_rate))
            try:
                for x in xs:
                    w.write(x)
                tmp = w.finish()
            except BaseException:
                w.abort()
                raise
            os.replace(tmp, final)
            if loop and s.format == "wav":
                add_smpl(final, s.sample_rate, *loop)
            return {"file": final.name, "frames": sum(len(x) for x in xs)}

        segs = {x.name: {"name": x.name, "loop": x.loop, "start_tick": x.start_tick, "end_tick": x.end_tick,
                         "length": tm.tick_to_sample(x.end_tick) - tm.tick_to_sample(x.start_tick), "layers": []} for x in g.segments}
        parts: dict = {}
        clipped = 0
        for view_name, tracks in views:
            player = _Player(module, layer_view(src, tracks), root, s, cancel, tick, dirs)
            if tracks is None:
                for tid, key, detail in player.problems:
                    res.warnings.append((key, {"track": src.tracks[tid].name if tid in src.tracks else "", "detail": detail}))
            for x in g.segments:
                a, b = tm.tick_to_sample(x.start_tick), tm.tick_to_sample(x.end_tick)
                stem = "_".join(_safe_name(v) for v in (cue, x.name, view_name) if v)
                m = segs[x.name]
                if x.loop:
                    first, body, tail, check = player.loop(a, b, (x.start_tick, x.end_tick))
                    n = b - a
                    info = {**write(stem, first, body, loop=(n, 2 * n)), "loop_start": n, "loop_end": 2 * n}
                    info["tail"] = write(f"{stem}_tail", tail)
                    if not check["steady"]:
                        res.warnings.append(("game.warn.not_steady", {"name": " ".join((x.name, view_name)).strip(), "difference": check["lap_difference"]}))
                    info["check"] = check
                    got = (first, body, tail)
                else:
                    y = player.once(a, b)
                    info = {**write(stem, y), "body": b - a}
                    got = (y[: b - a], None, y[b - a:])
                clipped += sum(int(np.count_nonzero(np.abs(v) > 1.0)) for v in got if v is not None)
                if tracks is None:
                    m["mix"] = info
                    parts[x.name] = got
                else:
                    m["layers"].append({"name": view_name, **info})
            st = player.e.stats()
            if int(st["non_finite_samples"]):
                raise RenderError("render.error.non_finite", str(st["non_finite_samples"]))
            player.close()
            player = None
        if clipped:
            res.warnings.append(("render.warn.clipped", {"count": clipped}))
        by_name = {x.name: x for x in g.segments}
        rules = []
        for r in g.transitions:
            pts = sync_points(src, tm, by_name[r.source], r.sync)
            d = {"from": r.source, "to": r.target, "sync": r.sync, "fade_ms": r.fade_ms, "via": r.via, "exit_points": [] if r.sync == "now" else pts}
            if s.previews:
                n = len(parts[r.source][0])
                asked = n + n // 3 if by_name[r.source].loop else n // 3
                x, at = join(parts, r, asked, pts, s.sample_rate)
                d["preview"] = {**write("_".join(_safe_name(v) for v in (cue, "preview", r.source, r.target)), x), "asked_at": asked, "switched_at": at}
            rules.append(d)
        meta = {"format": FORMAT, "version": 1, "cue": g.cue_name or src.info.name, "usage": g.usage, "tags": list(g.tags),
                "sample_rate": s.sample_rate, "channels": 2, "units": {"position": "samples", "end": "exclusive", "min_cut_fade_ms": CUT_MS, "tick": f"{C.PPQ} per quarter"},
                "tempo": [{"tick": p.tick, "bpm": p.bpm} for p in src.timing.tempo],
                "meter": [{"tick": p.tick, "numerator": p.numerator, "denominator": p.denominator} for p in src.timing.meter],
                "stem_policy": {"layers": "after track fader, own share of returns, without master effects", "mix": "with master effects",
                                "master_effects": [f.type_id for f in src.master.insert_effects if f.enabled]},
                "segments": [segs[x.name] for x in g.segments], "layers": [{"name": y.name, "tracks": [src.tracks[t].name for t in y.tracks]} for y in layers],
                "transitions": rules}
        res.meta = meta
        (stage / f"{cue}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if cancel is not None and cancel.is_set():
            raise _Cancelled()
        s.folder.mkdir(exist_ok=True)
        for f in sorted(stage.iterdir(), key=lambda f: f.suffix == ".json"):     # 메타데이터를 마지막에 바꾼다
            os.replace(f, s.folder / f.name)
            res.files.append(s.folder / f.name)
        if progress is not None:
            progress(1.0)
        if res.warnings:
            res.status = "done_with_warnings"
        return res
    except _Cancelled:
        return GameResult("cancelled")
    except RenderError as ex:
        return GameResult("failed", error_key=ex.key, error_detail=ex.detail)
    except OSError as ex:
        return GameResult("failed", error_key="render.error.write", error_detail=str(ex)[:200])
    finally:
        if player is not None:
            player.close()
        shutil.rmtree(stage, ignore_errors=True)
