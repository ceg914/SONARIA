#!/usr/bin/env python3
"""SFZ 패치의 파일 검사(PF-*)와 렌더 시험(PE-*). 기준: docs/ike/IKE_PATCH_VALIDATION_SPEC.md 4판.

이전 도구는 docs/ike/archive/ike_patch_probe_v1.py, _v2.py, _v3.py에 그대로 있다(정식 결과: 플루트 1판, 하프 3판).
음원과 SONARIA 엔진은 읽기만 한다. 렌더에는 이미 빌드된 sonaria_native 모듈이 필요하다.
  python docs/ike/tools/ike_patch_probe.py <패치.sfz> --out 결과.json            # 파일 검사 + 렌더
  python docs/ike/tools/ike_patch_probe.py <패치.sfz> --out 결과.json --static   # 파일 검사만
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import struct
import sys
import tempfile
from pathlib import Path

SR = 48000
SPEC = "4"
POLY = 256  # 제품 기본값(sonaria.audio.compile). sfizz는 더 크게 요청해도 256에서 멈춘다
CAP_S = 60.0  # 소리가 사라지기를 기다리는 한도
SHORT_S = 1.5  # 샘플 길이의 중앙값이 이보다 짧으면 "짧은 음"(기준 1장)
CUT_DB = -40.0  # PF-12: 녹음 끝이 가장 큰 구간보다 이만큼도 작아지지 않았으면 끊긴 것
NOTE = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}


def note_to_midi(s: str) -> int:
    """SFZ 음 이름. sfizz 1.2.3 readNoteValue와 같은 규칙(c4 = 60)."""
    s = s.strip().lower()
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    m = re.fullmatch(r"([a-g])([#b]?)(-?\d+)", s)
    if not m:
        raise ValueError(s)
    return NOTE[m[1]] + {"#": 1, "b": -1, "": 0}[m[2]] + (int(m[3]) + 1) * 12


def repeat_keys(keys) -> tuple[int, ...]:
    """PE-10 반복 렌더의 다섯 건반. 정해 둔 건반이 패치 밖이면 무음을 견주게 되므로, 그때는 패치의 음역에서 고르게 고른다."""
    fixed, have = (62, 71, 78, 88, 93), sorted(keys)
    return fixed if set(fixed) <= set(have) else tuple(sorted({have[round(i * (len(have) - 1) / 4)] for i in range(5)}))


def parse_sfz(path: Path):
    text = re.sub(r"//[^\n]*", "", path.read_text(encoding="utf-8", errors="replace"))
    ctx = {k: {} for k in ("control", "global", "master", "group")}
    regions, cur, gid, opcodes = [], None, -1, set()
    for m in re.finditer(r"<(\w+)>|([A-Za-z_][\w]*)=(.*?)(?=\s+[A-Za-z_]\w*=|\s*<\w+>|\s*\n|\s*$)", text):
        if m[1]:
            cur = m[1]
            if cur == "group":
                ctx["group"] = {}
                gid += 1
            elif cur == "region":
                regions.append({**ctx["global"], **ctx["master"], **ctx["group"], "_group": gid,
                                "_default_path": ctx["control"].get("default_path", "")})
            elif cur in ctx:
                ctx[cur] = {}
        else:
            opcodes.add(m[2])
            (regions[-1] if cur == "region" else ctx.setdefault(cur, {}))[m[2]] = m[3].strip()
    return regions, sorted(opcodes)


def wav_info(p: Path) -> dict:
    b = p.read_bytes()
    i, sr, align, data, loops, short = 12, None, None, None, 0, 0
    while i + 8 <= len(b):
        cid, n = b[i:i + 4], struct.unpack("<I", b[i + 4:i + 8])[0]
        if cid == b"fmt ":
            sr, align = struct.unpack("<I", b[i + 12:i + 16])[0], struct.unpack("<H", b[i + 20:i + 22])[0]
        elif cid == b"data":
            data = n
        elif cid == b"smpl":
            loops = struct.unpack("<I", b[i + 36:i + 40])[0]
        if cid == b"data" and i + 8 + n > len(b):
            short = i + 8 + n - len(b)
        i += 8 + n + (n & 1)
    return {"seconds": data / align / sr, "loops": loops, "missing_bytes": short}


def loops(r: dict, durations: dict) -> bool:
    """이 영역이 누르는 동안 되풀이되는가. loop_mode가 one_shot·no_loop이면 루프 표시가 있어도 되풀이하지 않는다."""
    mode = r.get("loop_mode", r.get("loopmode"))
    if mode:
        return mode in ("loop_continuous", "loop_sustain")
    return any(o in r for o in ("loop_start", "loopstart", "loop_end", "loopend")) or bool(durations.get(r["_wav"], {}).get("loops"))


def ending(p: Path, seconds: float) -> dict:
    """PF-12: 녹음이 끝날 때 남아 있는 크기(가장 큰 구간 대비 dB)."""
    import numpy as np
    import soundfile as sf
    x, sr = sf.read(p, always_2d=True, dtype="float64")
    lv = lambda a, b: 10 * np.log10(max(float((x[max(int(a), 0):int(b)] ** 2).mean()), 1e-24)) if int(b) > max(int(a), 0) else None  # noqa: E731
    w = int((0.2 if seconds > SHORT_S else 0.05) * sr)
    n = len(x)
    head = max((lv(i, i + w) for i in range(0, max(n - w, 1), max(w // 2, 1))), default=None)
    if head is None or head < -200:
        return {"end_db": None, "cut": False, "fast_ending": False}
    end = lv(n - 0.05 * sr, n) - head
    pre = lv(n - 0.3 * sr, n - 0.2 * sr) - head if n > 0.3 * sr else None
    return {"end_db": round(end, 1), "cut": end > CUT_DB, "fast_ending": bool(end <= CUT_DB and pre is not None and pre > CUT_DB and pre - end > 20)}


def pin_variant(st: dict, u: float, folder: Path, root: Path) -> Path:
    """무작위 값이 u일 때 고르는 영역만 남긴 임시 패치. 원본은 건드리지 않는다."""
    lines = []
    for r in st["_regions"]:
        if float(r.get("lorand", 0)) <= u < float(r.get("hirand", 1)) or (u >= 1 and float(r.get("hirand", 1)) >= 1):
            ops = {k: v for k, v in r.items() if k[0] != "_" and k not in ("lorand", "hirand", "sample", "default_path")}
            lines.append("<region>\n" + "\n".join(f"{k}={v}" for k, v in ops.items()) + f"\nsample={(r['_default_path'] + r['sample']).replace(chr(92), '/')}")
    for q in root.iterdir():
        if not (folder / q.name).exists():
            (folder / q.name).symlink_to(q.resolve())
    out = folder / f"__variant_{round(u * 1000)}.sfz"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


def spans(keys):
    keys, out = sorted(keys), []
    for k in keys:
        if out and out[-1][1] == k - 1:
            out[-1][1] = k
        else:
            out.append([k, k])
    return out


def static_checks(sfz: Path) -> dict:
    regions, opcodes = parse_sfz(sfz)
    root = sfz.parent
    missing, durations = [], {}
    arts: dict[int | None, dict] = {}
    for r in regions:
        wav = root / (r["_default_path"] + r["sample"]).replace("\\", "/")
        r["_wav"] = wav
        if not wav.is_file():
            missing.append(str(wav.relative_to(root)))
        elif wav not in durations:
            durations[wav] = wav_info(wav)
        r["_lo"], r["_hi"] = (note_to_midi(r.get(k, r.get("key", d))) for k, d in (("lokey", "0"), ("hikey", "127")))
        r["_vel"] = (int(r.get("lovel", 0)), int(r.get("hivel", 127)))
        r["_ks"] = note_to_midi(r["sw_last"]) if "sw_last" in r else None
        r["_center"] = note_to_midi(r.get("pitch_keycenter", r.get("key", "60")))
        a = arts.setdefault(r["_ks"], {"label": r.get("sw_label"), "regions": [], "groups": set()})
        a["regions"].append(r)
        a["groups"].add(r["_group"])
    out_arts, playing, ks_zone = [], set(), set()
    for r in regions:
        if "sw_lokey" in r:
            ks_zone.update(range(note_to_midi(r["sw_lokey"]), note_to_midi(r["sw_hikey"]) + 1))
    for ks, a in arts.items():
        keys, layers, gaps = set(), {}, []
        for r in a["regions"]:
            for k in range(r["_lo"], r["_hi"] + 1):
                keys.add(k)
                layers.setdefault(k, set()).add(r["_vel"])
        playing |= keys
        for k, ls in layers.items():
            cov = set()
            for lo, hi in ls:
                cov.update(range(max(lo, 1), hi + 1))
            if len(cov) != 127:
                gaps.append(k)
        by = {}
        for k, ls in layers.items():
            by.setdefault(tuple(sorted(ls)), []).append(k)
        rnd = sorted({(float(r["lorand"]), float(r.get("hirand", 1))) for r in a["regions"] if "lorand" in r})
        ds = [durations[r["_wav"]]["seconds"] for r in a["regions"] if r["_wav"] in durations]
        out_arts.append({"keyswitch": ks, "label": a["label"], "regions": len(a["regions"]), "key_spans": spans(keys),
                         "velocity_layers": [{"key_spans": spans(v), "layers": [list(x) for x in k]} for k, v in
                                             sorted(by.items(), key=lambda t: min(t[1]))],
                         "velocity_gap_keys": gaps, "random_ranges": [list(x) for x in rnd],
                         # seq_length=1은 순서가 하나뿐이라 바뀌지 않는다(명세 1장 "순서대로 바뀌는 경우만")
                         "round_robin": any(int(r.get(o, 1)) > 1 for r in a["regions"] for o in ("seq_length", "seq_position")),
                         "sample_roots": sorted({r["_center"] for r in a["regions"]}),
                         "max_shift_semitones": max(max(abs(r["_lo"] - r["_center"]), abs(r["_hi"] - r["_center"])) for r in a["regions"]),
                         "sample_seconds": [round(min(ds), 2), round(max(ds), 2)] if ds else None,
                         "class": None if not ds else "short" if statistics.median(ds) <= SHORT_S else "sustain"})
    names = " ".join(str(r["_wav"].name) for r in regions) + " " + " ".join(str(a["label"]) for a in arts.values())
    tech = {t: bool(re.search(p, names, re.I)) for t, p in {
        "staccato": "stac", "vibrato": r"(?<!non-)vib", "legato": "legato|_leg", "flutter_tongue": "flutter|frull|flz",
        "double_tongue": "double|dbl", "triple_tongue": "triple|trpl", "harmonics": "harm", "multiphonics": "multiph",
        "glissando": "gliss", "pres_de_la_table": "table|pdlt", "damped": "damp|muted|etouff|mute(?!x)", "bisbigliando": "bisb", "nail": "nail"}.items()}
    union = sorted(playing)
    default = next((note_to_midi(r["sw_default"]) for r in regions if "sw_default" in r), None)
    silent_in_union = {str(a["keyswitch"]): spans(set(union) - {k for lo, hi in a["key_spans"] for k in range(lo, hi + 1)}) for a in out_arts}
    in_loop = {r["_wav"] for r in regions if loops(r, durations)}
    ends = {w: ending(w, d["seconds"]) for w, d in durations.items() if w not in in_loop and not d["missing_bytes"]}
    keys_of = lambda w: spans({k for r in regions if r["_wav"] == w for k in range(r["_lo"], r["_hi"] + 1)})  # noqa: E731
    rel = lambda w: str(w.relative_to(root))  # noqa: E731
    lic = [p.name for p in root.glob("*") if p.name.lower().startswith(("license", "readme"))]
    res = {
        "PF-01": {"result": "FAIL" if missing else "PASS", "samples": len(durations), "missing": missing},
        "PF-02": {"result": "WARN" if any(silent_in_union.values()) else "PASS", "union": spans(union), "keys_missing_per_keyswitch": silent_in_union},
        "PF-03": {"result": "FAIL" if ks_zone & playing else ("PASS" if ks_zone else "N/A"), "keyswitch_zone": spans(ks_zone), "default": default},
        "PF-04": {"result": "FAIL" if any(a["velocity_gap_keys"] for a in out_arts) else "PASS"},
        "PF-05": {"result": "측정", "random": {str(a["keyswitch"]): a["random_ranges"] for a in out_arts}, "round_robin": any(a["round_robin"] for a in out_arts)},
        "PF-06": {"result": "측정", "loop_opcodes": [o for o in opcodes if o.startswith("loop")], "wav_with_smpl_loop": sum(1 for d in durations.values() if d["loops"]),
                  "loops": bool(in_loop), "regions": len(regions), "looping_regions": sum(loops(r, durations) for r in regions)},
        "PF-07": {"result": "측정", "opcodes": opcodes, "cc_opcodes": [o for o in opcodes if re.search(r"cc\d*$|cc\d", o)], "trigger_opcode": "trigger" in opcodes,
                  "choke_opcodes": [o for o in opcodes if o in ("off_by", "offby", "polyphony", "note_polyphony", "group")],
                  "loop_mode": sorted({r[k] for r in regions for k in ("loop_mode", "loopmode") if k in r})},
        "PF-08": {"result": "측정", "techniques_named": tech},
        "PF-09": {"result": "측정", "files": lic},
        "PF-11": {"result": "측정", "by_keyswitch": {str(a["keyswitch"]): {"sample_roots": a["sample_roots"], "max_shift_semitones": a["max_shift_semitones"]} for a in out_arts}},
        "PF-12": {"result": "N/A" if not ends else "WARN" if any(e["cut"] for e in ends.values()) else "PASS", "threshold_db": CUT_DB,
                  "cut": {rel(w): {"end_db": e["end_db"], "keys": keys_of(w), "seconds": round(durations[w]["seconds"], 2)} for w, e in ends.items() if e["cut"]},
                  "fast_ending": {rel(w): e["end_db"] for w, e in ends.items() if e["fast_ending"]},
                  "end_db_range": [min(v), max(v)] if (v := [e["end_db"] for e in ends.values() if e["end_db"] is not None]) else None},
        "PF-10": {"result": "FAIL" if any(d["missing_bytes"] for d in durations.values()) else "PASS",
                  "truncated": {str(w.relative_to(root)): d["missing_bytes"] for w, d in durations.items() if d["missing_bytes"]}}}
    return {"tests": res, "articulations": out_arts, "_regions": regions, "_dur": durations}


def estimate_f0(x, sr=SR):
    """기대 음을 쓰지 않는 기본 주파수 추정(옥타브 오류를 잡으려고): YIN으로 대강 잡고 스펙트럼 봉우리로 다듬는다. 25~4500 Hz."""
    import numpy as np
    m = x.mean(axis=1).astype(np.float64)
    n = min(len(m), 16384)
    if n < 4096:
        return None
    s = len(m) // 2 - n // 2
    w = m[s:s + n] - m[s:s + n].mean()
    half = n // 2
    lo, hi = sr // 4500, min(sr // 25, half - 1)
    c2 = np.concatenate([[0.0], np.cumsum(w * w)])
    size = 2 * n
    ac = np.fft.irfft(np.conj(np.fft.rfft(w[:half], size)) * np.fft.rfft(w, size), size)[:hi + 1]
    t = np.arange(hi + 1)
    d = c2[half] + (c2[t + half] - c2[t]) - 2 * ac
    cm = d[1:] * t[1:] / np.maximum(np.cumsum(d[1:]), 1e-20)  # cm[k]는 지연 k+1
    c = next((k + 1 for k in range(lo - 1, hi - 1) if cm[k] < 0.15 and cm[k] <= cm[k + 1]), int(np.argmin(cm[lo - 1:]) + lo))
    coarse, nn = sr / c, len(m)
    sp = np.abs(np.fft.rfft((m - m.mean()) * np.hanning(nn), 4 * nn))
    fr = sr / (4 * nn)
    band = lambda f: (max(int(f * 0.94 / fr), 1), min(int(f * 1.06 / fr) + 2, len(sp) - 1))  # noqa: E731
    # 높은 음은 지연 해상도가 낮아 한 옥타브 아래로 잡히기도 한다. 그 자리에 봉우리가 없으면 배수로 옮긴다
    k = next((k for k in (1, 2, 3) if coarse * k < sr / 2.2 and sp[slice(*band(coarse * k))].max() >= 0.02 * sp.max()), 1)
    a, b = band(coarse * k)
    i = a + int(np.argmax(sp[a:b]))
    p, q, r = (np.log(sp[k] + 1e-20) for k in (i - 1, i, i + 1))
    return (i + 0.5 * (p - r) / (p - 2 * q + r)) * fr


# ------------------------------------------------------------------ 렌더
def render_checks(sfz: Path, st: dict, build: Path) -> dict:
    import numpy as np
    sys.path.insert(0, str(build))
    import ike_cause as cause
    import ike_pitch as pitch
    import sonaria_native as sn

    why = cause.analyse(sfz, st, sn)

    def with_cause(test, rows):
        """WARN·FAIL인 키스위치에 원인을 적는다. 판정은 바꾸지 않는다."""
        for ks, r in rows.items():
            if r["result"] in ("WARN", "FAIL"):
                c = why["by_keyswitch"].get(ks, {}).get("cause", {}).get(test, "unknown")
                r["cause"] = c[{"uneven": "uneven", "same_waveform": "same_waveform"}.get(r["reason"], "not_sounding")] if isinstance(c, dict) else c
        return rows

    db = lambda v: float(20 * np.log10(max(float(v), 1e-12)))  # noqa: E731
    rms = lambda x: db(np.sqrt(np.mean(np.square(x, dtype=np.float64)))) if len(x) else -240.0  # noqa: E731
    pk = lambda x: db(np.abs(x).max()) if len(x) else -240.0  # noqa: E731
    zone = {k for lo, hi in st["tests"]["PF-03"]["keyswitch_zone"] for k in range(lo, hi + 1)}
    arts = st["articulations"]

    class Rig:
        def __init__(s, kind, poly=POLY, path=sfz):
            s.e = sn.Engine(float(SR), 4096, 960)
            s.t = s.e.add_track("p", kind, str(path), 0, 0, poly, True)
            s.info = s.e.tracks()[0]["info"]

        def r(s, sec):
            return s.e.render(int(sec * SR) // 64 * 64, 512)

        def ks(s, k):
            if k is not None:
                s.e.live_note(s.t, k, 100, True); s.e.render(64, 64)
                s.e.live_note(s.t, k, 0, False); s.e.render(64, 64)

        def note(s, ks, key, vel, hold, tail=0.0):
            s.e.panic(); s.r(0.03); s.ks(ks)
            s.e.live_note(s.t, key, vel, True)
            x = s.r(hold)
            s.e.live_note(s.t, key, 0, False)
            y = s.r(tail) if tail else x[:0]
            return x, y

    def t_at(x, frac, win=0.3):
        a = np.abs(x[: int(win * SR)]).max(axis=1)
        return float(np.argmax(a >= frac * a.max())) * 1000 / SR if a.max() > 0 else None

    def corr(a, b, lag=1200):
        a, b = (v.mean(axis=1).astype(np.float64) for v in (a, b))
        n = min(len(a), len(b)); a, b = a[:n], b[:n]
        if np.sqrt((a @ a) * (b @ b)) < 1e-12:
            return 0.0
        size = 2 * n
        cc = np.fft.irfft(np.fft.rfft(a, size) * np.conj(np.fft.rfft(b, size)), size)
        best = max(np.abs(cc[:lag]).max(), np.abs(cc[-lag:]).max())
        return float(best / np.sqrt((a @ a) * (b @ b)))

    def kset(a):
        return [k for lo, hi in a["key_spans"] for k in range(lo, hi + 1)]

    def three(a):
        ks = kset(a)
        return [ks[2], ks[len(ks) // 2], ks[-4]]

    rig = Rig("sfizz")

    def reps(a):  # 기준 1장: 변주(무작위·라운드 로빈)가 있으면 5회 이상 반복
        return 8 if a["random_ranges"] or a["round_robin"] else 1

    def until_silent(r, floor, cap=CAP_S):
        """피크가 floor(진폭) 아래로 1초 이상 내려갈 때까지 렌더한다. (이어 붙인 소리, 한도에 걸렸나)"""
        parts, quiet, sec = [], 0.0, 0.0
        while sec < cap:
            parts.append(r.r(0.5)); sec += 0.5
            quiet = quiet + 0.5 if np.abs(parts[-1]).max() <= floor else 0.0
            if quiet >= 1.0:
                return np.concatenate(parts), False
        return np.concatenate(parts), True

    def t_below(x, ref, db_):
        """피크 ref보다 db_만큼 작아진 뒤 다시 커지지 않는 첫 시각(ms). 끝까지 안 내려가면 None."""
        i = np.nonzero(np.abs(x).max(axis=1) > ref * 10 ** (db_ / 20))[0]
        return 0.0 if not len(i) else None if i[-1] >= len(x) - 64 else round(float(i[-1]) * 1000 / SR, 1)

    def by_octave(m):
        """MIDI 옥타브(C~B)마다의 중앙값."""
        g = {}
        for k, v in m.items():
            g.setdefault(f"C{k // 12 - 1}", []).append(v)
        return {o: round(float(np.median(v)), 2) for o, v in g.items()}

    def recorded_s(r, key):
        """이 건반으로 옮겨 읽었을 때 녹음이 끝나는 시각(초)."""
        return st["_dur"][r["_wav"]]["seconds"] * 2 ** ((r["_center"] - key) * float(r.get("pitch_keytrack", 100)) / 1200)

    def decay_rate(x, stop):
        """감쇠 속도(dB/s). 가장 큰 순간의 0.1초 뒤부터 40 dB 줄거나 녹음이 끝나기 0.1초 전까지. 구간이 0.5초나 6 dB에 못 미치면 None."""
        w = int(0.05 * SR)
        e = np.array([rms(x[i:i + w]) for i in range(0, int(min(stop - 0.1, len(x) / SR) * SR) - w, w)])
        if len(e) < 12:
            return None
        i = int(np.argmax(e)) + 2
        low = np.nonzero(e[i:] <= e.max() - 40)[0]
        y = e[i: i + int(low[0]) if len(low) else None]
        if len(y) < 10 or y[0] - y[-1] < 6:
            return None
        return round(float(-np.polyfit(np.arange(len(y)) * 0.05, y, 1)[0]), 2)

    def level(a, key, vel, sec=1.0):
        return float(np.mean([rms(rig.note(a["keyswitch"], key, vel, sec)[0][int(0.1 * SR):SR]) for _ in range(reps(a))]))

    def onset(a, key, vel):
        ts = [t for t in (t_at(rig.note(a["keyswitch"], key, vel, 0.35)[0], 0.1) for _ in range(reps(a))) if t is not None]
        return float(np.median(ts)) if ts else None  # 순환 변주의 빈 순번은 소리가 없다

    out, raw = {}, {}
    name = lambda a: str(a["keyswitch"])  # noqa: E731

    # PE-00: 앞 음이 다음 측정에 섞이지 않는가. 이것이 틀리면 나머지 시험을 믿을 수 없다
    p00 = {}
    for a in arts:
        rig.e.panic(); rig.r(0.05); rig.ks(a["keyswitch"])
        for k in three(a) + kset(a)[:3]:
            rig.e.live_note(rig.t, k, 127, True)
        rig.r(1.0); rig.e.panic(); rig.r(0.03)
        left = pk(rig.r(0.5))
        fresh = Rig("sfizz")
        k = three(a)[1]
        same = reps(a) > 1 or bool(np.array_equal(rig.note(a["keyswitch"], k, 100, 1.0)[0], fresh.note(a["keyswitch"], k, 100, 1.0)[0]))
        fresh.e.shutdown()
        p00[name(a)] = {"result": "PASS" if left < -90 and same else "FAIL", "residual_peak_dbfs": round(left, 1), "same_as_fresh_engine": same if reps(a) == 1 else "변주가 있어 비교하지 않음"}
    out["PE-00"] = {"result": "FAIL" if any(v["result"] == "FAIL" for v in p00.values()) else "PASS", "by_keyswitch": p00}
    if out["PE-00"]["result"] == "FAIL":
        out.update({f"PE-{i:02d}": {"result": "BLOCKED", "reason": "PE-00 불합격: 음을 따로 떼어 잴 수 없다"} for i in range(1, 14)})
        rig.e.shutdown()
        return {"tests": out, "engines": {}, "per_key": raw, "cause_evidence": why}

    # PE-01·02·05·09를 한 번의 훑기로
    p01, p02, p05, p09 = {}, {}, {}, {}
    for a in arts:
        keys, silent_bad, loud_bad, cents, t10, lev, none, split = set(kset(a)), [], [], {}, {}, {}, [], {}
        for key in range(128):
            if key in zone:
                continue
            x, _ = rig.note(a["keyswitch"], key, 100, 1.5 if key in keys else 0.5)
            p = pk(x)
            if key in keys:
                if p < -60:
                    silent_bad.append(key)
                    if p < -90:
                        none.append(key)
                    continue
                act = np.nonzero(np.abs(x).max(axis=1) > 10 ** ((p - 30) / 20))[0]
                seg = x[int(0.3 * SR): min(int(1.0 * SR), int(act[-1]))]
                short = len(seg) < 0.2 * SR
                part = seg if not short else x[int(0.05 * SR):int(act[-1])]
                f, old = pitch.estimate(part, SR), estimate_f0(part)
                if f:
                    cents[key] = (round(pitch.cents(f["hz"], key), 1), short)
                    if old and not short and abs(1200 * np.log2(old / f["hz"])) > 50:
                        split[key] = {"cents": cents[key][0], "cents_spec3_method": round(pitch.cents(old, key), 1), "fundamental_db": f["fundamental_db"], "strongest_harmonic": f["strongest"]}
                t10[key] = onset(a, key, 100) if reps(a) > 1 else t_at(x, 0.1)
                lev[key] = round(level(a, key, 100) if reps(a) > 1 else rms(x[int(0.1 * SR):SR]), 2)
            elif p >= -90:
                loud_bad.append(key)
        p01[name(a)] = {"should_sound_but_silent": silent_bad, "no_sound": none, "too_quiet": sorted(set(silent_bad) - set(none)), "should_be_silent_but_sounds": loud_bad, "sounding": spans(keys - set(silent_bad))}
        full = {k: c for k, (c, s) in cents.items() if not s}
        worst = max((abs(c) for c in full.values()), default=None)
        p02[name(a)] = {"result": "측정" if not full else "FAIL" if worst > 35 else "WARN" if worst > 20 or split else "PASS", "methods_disagree": split,
                        "keys_judged": len(full), "median_cents": round(float(np.median(list(full.values()))), 1) if full else None,
                        "worst_abs_cents": worst, "over_20": {str(k): c for k, c in full.items() if abs(c) > 20},
                        "short_note_keys": len(cents) - len(full), "short_keys": spans(k for k, (_, s) in cents.items() if s), "short_worst_abs_cents": max((abs(c) for c, s in cents.values() if s), default=None)}
        if len(lev) < 2:  # 소리 나는 건반이 없거나 하나뿐: PE-01이 불합격이고, 여기서는 잴 것이 없다
            p05[name(a)] = p09[name(a)] = {"result": "BLOCKED", "reason": f"소리 나는 건반 {len(lev)}개"}
            continue
        soft = [t for t in (onset(a, k, 40) for k in sorted(t10)) if t is not None]
        md, ms = float(np.median(list(t10.values()))), float(np.median(soft)) if soft else float("inf")
        p05[name(a)] = {"grade": "A" if md <= 20 else "B" if md <= 50 else "C", "median_t10_ms_vel100": round(md, 1), "median_t10_ms_vel40": round(ms, 1),
                        "grade_vel40": "A" if ms <= 20 else "B" if ms <= 50 else "C", "range_ms_vel100": [round(min(t10.values()), 1), round(max(t10.values()), 1)],
                        "by_octave_ms_vel100": by_octave(t10), "result": "WARN" if abs(md - ms) > 30 else "측정"}
        ks_ = sorted(lev)
        diffs = {f"{i}-{j}": round(abs(lev[i] - lev[j]), 2) for i, j in zip(ks_, ks_[1:]) if j == i + 1}
        wd = max(diffs.values(), default=0.0)
        p09[name(a)] = {"result": "PASS" if wd <= 4 else "WARN" if wd <= 6 else "FAIL", "worst_adjacent_db": wd,
                        "over_4db": {k: v for k, v in diffs.items() if v > 4}, "total_spread_db": round(max(lev.values()) - min(lev.values()), 2), "by_octave_median_dbfs": by_octave(lev)}
        raw[name(a)] = {"level_db_vel100": lev, "cents": {k: c for k, (c, _) in cents.items()}, "t10_ms_vel100": {k: round(v, 1) for k, v in t10.items()}}
    worst_of = lambda rs: next((w for w in ("FAIL", "BLOCKED", "WARN", "PASS", "측정", "N/A") if w in rs), "측정")  # noqa: E731
    out["PE-01"] = {"result": "FAIL" if any(v["should_sound_but_silent"] or v["should_be_silent_but_sounds"] for v in p01.values()) else "PASS", "by_keyswitch": p01}
    out["PE-02"] = {"result": worst_of([v["result"] for v in p02.values()]), "by_keyswitch": p02}

    # PE-03
    alone = {}
    for a in arts:
        if a["keyswitch"] is not None:
            rig.e.panic(); rig.r(0.05)
            rig.e.live_note(rig.t, a["keyswitch"], 100, True); x = rig.r(0.5); rig.e.live_note(rig.t, a["keyswitch"], 0, False)
            alone[name(a)] = round(pk(x), 1)
    common = sorted(set.intersection(*(set(kset(a)) for a in arts)))
    mid = common[len(common) // 2]
    shots = {name(a): rig.note(a["keyswitch"], mid, 100, 1.0)[0] for a in arts}
    pair = {f"{i}/{j}": round(corr(shots[i], shots[j]), 3) for n_, i in enumerate(shots) for j in list(shots)[n_ + 1:]}
    # 고르는 샘플 파일이 키스위치마다 다른가(SFZ 규정)와, 실제로 다른 소리가 나왔는가(비트 비교)를 함께 본다
    files = {name(a): {str(r["_wav"].name) for r in cause.picked(st["_regions"], a["keyswitch"], mid, 100)} for a in arts}
    same = [f"{i}/{j}" for n_, i in enumerate(shots) for j in list(shots)[n_ + 1:] if files[i] & files[j] or np.array_equal(shots[i], shots[j])]
    persist = {}
    for a in arts:
        variants = [rig.note(a["keyswitch"], mid, 100, 0.4)[0] for _ in range(12 if reps(a) > 1 else 1)]
        rig.e.panic(); rig.r(0.03); rig.ks(a["keyswitch"])
        ok = 0
        for _ in range(10):
            rig.e.live_note(rig.t, mid, 100, True); x = rig.r(0.4)
            rig.e.live_note(rig.t, mid, 0, False); rig.e.panic(); rig.r(0.03)
            ok += max(corr(x, v) for v in variants) > 0.98
        persist[name(a)] = ok
    out["PE-03"] = {"result": "N/A" if not alone else "PASS" if all(v < -90 for v in alone.values()) and not same and all(v == 10 for v in persist.values()) else "FAIL",
                    "keyswitch_alone_peak_dbfs": alone, "same_sound_pairs": same, "waveform_correlation": pair, "persist_of_10": persist, "key": mid}

    # PE-04
    p04, vels = {}, list(range(8, 128, 7))
    for a in arts:
        rows = {}
        for key in three(a):
            lv = [level(a, key, v) for v in vels]
            drop = max((lv[i] - lv[i + 1] for i in range(len(lv) - 1)), default=0)
            layers = next(l["layers"] for l in a["velocity_layers"] if any(lo <= key <= hi for lo, hi in l["key_spans"]))
            steps = {}
            for lo, _ in layers:
                if lo > 1:
                    p_, q_ = level(a, key, lo - 1), level(a, key, lo)
                    steps[str(lo)] = round(q_ - p_, 2)
            rows[str(key)] = {"worst_drop_db": round(max(drop, 0), 2), "range_db": round(lv[-1] - lv[0], 1), "layer_step_db": steps}
        bad = any(r["worst_drop_db"] > 1 for r in rows.values())
        warn = any(abs(s) > 6 for r in rows.values() for s in r["layer_step_db"].values()) or any(r["range_db"] < 12 for r in rows.values())
        p04[name(a)] = {"renders_per_point": reps(a), "result": "FAIL" if bad else "WARN" if warn else "PASS", "keys": rows}
    out["PE-04"] = {"result": worst_of([v["result"] for v in p04.values()]), "by_keyswitch": with_cause("PE-04", p04)}
    out["PE-05"] = {"result": worst_of([v["result"] for v in p05.values()]), "by_keyswitch": with_cause("PE-05", p05)}

    # PE-06
    p06 = {}
    for a in arts:
        rows = {}
        for key in three(a):
            x, _ = rig.note(a["keyswitch"], key, 100, 0.8)  # 여기서 이미 건반을 뗐다
            peak = np.abs(x).max()
            if peak < 1e-3:
                rows[str(key)] = {"silent": True}
                continue
            y, capped = until_silent(rig, peak * 1e-3)
            rig.e.panic(); rig.r(0.03); rig.ks(a["keyswitch"])
            rig.e.live_note(rig.t, key, 100, True); rig.r(0.8)
            held, held_capped = until_silent(rig, peak * 1e-3)
            rig.e.live_note(rig.t, key, 0, False)
            one = slice(int(0.9 * SR), int(1.1 * SR))
            full = np.concatenate([x, y]); n0 = len(x); d = np.abs(np.diff(full, axis=0)).max(axis=1)
            ref = d[n0 - int(0.2 * SR): n0 - int(0.005 * SR)].max()
            at = d[n0 - int(0.005 * SR): n0 + int(0.005 * SR)].max()
            rows[str(key)] = {"attack_t10_t90_ms": round(t_at(x, 0.9, 0.8) - t_at(x, 0.1, 0.8), 1), "release_to_-60db_ms": t_below(y, peak, -60), "release_capped": capped,
                              "held_to_-60db_ms": t_below(held, peak, -60), "held_capped": held_capped,
                              "release_effect_at_1s_db": round(rms(y[one]) - rms(held[one]), 1) if np.abs(held[one]).max() > 0 and np.abs(y[one]).max() > 0 else None,
                              "release_click_ratio": round(float(at / ref), 2) if ref > 0 else None}
        p06[name(a)] = {"result": "WARN" if any((r.get("release_click_ratio") or 0) > 4 for r in rows.values()) else "측정", "keys": rows}
    out["PE-06"] = {"result": worst_of([v["result"] for v in p06.values()]), "by_keyswitch": p06}

    # PE-07
    p07 = {}
    for a in arts:
        looped = any(loops(r, st["_dur"]) for r in st["_regions"] if r["_ks"] == a["keyswitch"])
        rows = {}
        for key in three(a):
            x, _ = rig.note(a["keyswitch"], key, 100, 30.0)
            if looped:
                diff = rms(x[25 * SR:]) - rms(x[2 * SR:5 * SR])
                rows[str(key)] = {"late_minus_early_db": round(diff, 2), "ok": abs(diff) <= 6}
                continue
            last = cause.last_sound(x)
            exp = [cause.last_sound(cause.expected(r, key, 100, 30.0)) for r in cause.picked(st["_regions"], a["keyswitch"], key, 100)]
            near = min(exp, key=lambda e: abs(e - last))
            rows[str(key)] = {"last_sound_s": round(last, 3), "recording_last_sound_s": round(near, 3), "max_sustain_s": round(cause.last_sound(x, -40.0), 2),
                              "ok": abs(last - near) <= max(cause.END_S, cause.END_REL * near)}
        decay = {}
        for key in [] if looped else kset(a)[::3]:
            x, _ = rig.note(a["keyswitch"], key, 100, 30.0)
            row = {str(d_): t_below(x, np.abs(x).max(), d_) for d_ in (-20, -40, -60)}
            stop = max(recorded_s(r, key) for r in cause.picked(st["_regions"], a["keyswitch"], key, 100))
            # 녹음이 끝나서 조용해진 것은 감쇠가 아니다: 적어도 그만큼이라는 뜻으로만 쓴다
            row["recording_end"] = [k for k, v in row.items() if v is not None and v / 1000 >= stop - max(cause.END_S, cause.END_REL * stop)]
            decay[str(key)] = {**row, "recording_s": round(stop, 2), "db_per_s": decay_rate(x, stop)}
        p07[name(a)] = {"result": "PASS" if all(r["ok"] for r in rows.values()) else "FAIL", "looped": looped, "keys": rows, "decay_ms_by_key": decay}
    out["PE-07"] = {"result": worst_of([v["result"] for v in p07.values()]), "looped": any(v["looped"] for v in p07.values()), "by_keyswitch": with_cause("PE-07", p07)}

    # PE-08
    def sequence(a, key, gap, n, r):
        """8번 가운데 앞의 n번만 친 렌더. 칸의 경계는 n과 관계없이 같다."""
        r.e.panic(); r.r(0.05); r.ks(a["keyswitch"])
        segs = []
        for i in range(8):
            if i < n:
                r.e.live_note(r.t, key, 100, True)
            x1 = r.r(gap * 0.7)
            if i < n:
                r.e.live_note(r.t, key, 0, False)
            segs.append(np.concatenate([x1, r.r(gap * 0.3)]))
        return segs

    tmp = tempfile.TemporaryDirectory()
    choke = bool(st["tests"]["PF-07"]["choke_opcodes"])

    def variants(a):
        """무작위 변주를 하나씩 고정한 엔진들. 변주가 없거나 고정할 수 없으면 빈 목록."""
        if not a["random_ranges"] or choke or a["round_robin"]:
            return []
        edges = sorted({0.0, 1.0} | {v for r in a["random_ranges"] for v in r})
        return [Rig("sfizz", path=pin_variant(st, (p + q) / 2, Path(tmp.name), sfz.parent)) for p, q in zip(edges, edges[1:])]

    def own_part(a, key, gap, get):
        """n번째 음의 몫 = (n번 친 렌더) - (n-1번 친 렌더). 앞 음의 여운이 빠진다."""
        runs = []
        for n in range(9):
            r, close = get()
            runs.append(sequence(a, key, gap, n, r))
            if close:
                r.e.shutdown()
        return [runs[i + 1][i] - runs[i][i] for i in range(8)]

    def repeat(a, key, gap, pinned):
        """무작위 변주는 변주를 하나씩 고정해 잰다. 순환 변주는 순번이 이어지므로 새 엔진에서 센다."""
        if pinned:
            own, how = [v for r in pinned for v in own_part(a, key, gap, lambda r=r: (r, False))], "pinned_variant"
        elif a["random_ranges"]:
            own, how = sequence(a, key, gap, 8, rig), "segment"
        else:
            own, how = own_part(a, key, gap, lambda: (Rig("sfizz"), True) if a["round_robin"] else (rig, False)), "own_contribution"
        lv = [rms(v) for v in own]
        # 앞 음의 여운은 16비트보다 정밀하게 빠지지만 0은 아니다. 피크 -90 dBFS 아래를 "소리 없음"으로 본다
        missing = sum(pk(v) < -90 for v in own)
        return {"sounded": sum(v > -60 for v in lv), "of": len(lv), "missing": missing, "loudest_dbfs": round(max(lv), 1), "spread_db": round(max(lv) - min(lv), 2), "method": how}

    def distinct(a, key, pinned):
        """따로 떼어 친 음(0.5초)에서 서로 다른 파형의 수. 앞 음의 여운이 섞이지 않는다. 고정한 변주가 있으면 변주끼리 비교한다."""
        uniq = []
        for r in pinned or [rig] * 8:
            x = r.note(a["keyswitch"], key, 100, 0.5)[0]
            if pk(x) > -60 and all(corr(x, u) < 0.98 for u in uniq):
                uniq.append(x)
        return len(uniq)

    def why_silent(rows):
        bad = [r for r in rows if r["sounded"] < r["of"]]
        return None if not bad else "missing" if any(r["missing"] for r in bad) else "too_quiet" if all(r["loudest_dbfs"] <= -60 for r in bad) else "weakened"

    p08 = {}
    for a in arts:
        rows, shortest, waves, pinned = {}, {}, {}, variants(a)
        for key in three(a):
            waves[str(key)] = distinct(a, key, pinned)
            for gap in (0.125, 0.1875, 0.25, 0.375, 0.5):
                r = repeat(a, key, gap, pinned)
                if gap in (0.125, 0.5):
                    rows[f"{key}@{int(gap * 1000)}ms"] = r
                if r["sounded"] == r["of"]:
                    shortest.setdefault(str(key), int(gap * 1000))
        judged = [r for k, r in rows.items() if k.endswith("@500ms") or a["class"] == "short"]
        silent = why_silent(judged)
        for r_ in pinned:
            r_.e.shutdown()
        reason = (silent if silent else "uneven" if any(r["spread_db"] > 3 for r in judged)
                  else "same_waveform" if any(v <= 1 for v in waves.values()) else None)
        p08[name(a)] = {"result": "FAIL" if silent else "WARN" if reason else "PASS", "reason": reason, "class": a["class"], "distinct_waveforms": waves, "min_repeat_ms": {str(k): shortest.get(str(k)) for k in three(a)}, "notes": rows}
    out["PE-08"] = {"result": worst_of([v["result"] for v in p08.values()]), "by_keyswitch": with_cause("PE-08", p08)}
    tmp.cleanup()
    out["PE-09"] = {"result": worst_of([v["result"] for v in p09.values()]), "by_keyswitch": with_cause("PE-09", p09)}

    # PE-10
    q = {}
    for a in arts:
        a1, a2 = Rig("sfizz"), Rig("sfizz")
        rows = {}
        for key in three(a):
            a1.e.panic(); a1.r(0.03); idle = a1.r(0.2)
            x, y = a1.note(a["keyswitch"], key, 127, 1.0)[0], a2.note(a["keyswitch"], key, 127, 1.0)[0]
            rows[str(key)] = {"non_finite": int((~np.isfinite(x)).sum()), "peak_dbfs": round(pk(x), 1), "dc_dbfs": round(db(abs(float(x.mean()))), 1),
                              "idle_peak_dbfs": round(pk(idle), 1), "bit_identical": bool(np.array_equal(x, y))}
        ok = all(r["non_finite"] == 0 and r["peak_dbfs"] <= 0 and r["dc_dbfs"] <= -60 and r["idle_peak_dbfs"] <= -80 for r in rows.values())
        det = all(r["bit_identical"] for r in rows.values())
        a1.e.shutdown(); a2.e.shutdown()
        q[name(a)] = {"result": "PASS" if ok and (det or a["random_ranges"]) else "FAIL", "random_exception": bool(a["random_ranges"]) and not det, "keys": rows}
    import ike_render_dropout as drop
    stress = drop.run(sfz, build, "sfizz", keys=repeat_keys(set().union(*map(kset, arts))), truth=True)
    out["PE-10"] = {"result": worst_of([v["result"] for v in q.values()] + (["FAIL"] if stress["different_renders"] or stress["sample_failures"] else [])),
                    "by_keyswitch": q, "fresh_engine_repeat": stress}

    # PE-11
    rig.e.panic(); rig.r(0.05); rig.ks(arts[0]["keyswitch"])
    ks3 = three(arts[0])
    for k in ks3:
        rig.e.live_note(rig.t, k, 110, True)
    rig.r(1.0)
    for k in ks3:
        rig.e.live_note(rig.t, k, 0, False)
    one_shot = [r for r in st["_regions"] if (r.get("loop_mode") or r.get("loopmode")) == "one_shot" and r["_wav"] in st["_dur"]]
    longest = max((st["_dur"][r["_wav"]]["seconds"] * 2 ** ((r["_center"] - r["_lo"]) / 12) for r in one_shot), default=0.0)  # 건반을 떼도 끝까지 나는 샘플
    wait = min(max(5.0, max(float(r.get("ampeg_release", 0)) for r in st["_regions"]) + 1.0, longest + 1.0), CAP_S)
    tail = rig.r(wait)
    end = pk(tail[-SR // 2:])
    voices = rig.e.tracks()[0].get("active_voices")
    out["PE-11"] = {"result": "PASS" if end < -90 and voices in (0, None) else "FAIL", "waited_s": round(wait, 1), "wait_capped": wait == CAP_S, "tail_peak_dbfs": round(end, 1),
                    "last_sound_after_release_ms": t_below(tail, 1.0, -90), "voices": voices}

    # PE-13
    STEP = 2432  # 50.7 ms(64프레임의 배수라 어느 렌더에서나 음이 같은 자리에서 시작한다)

    def play(r, a, plan, frames):
        """plan: (켜는 칸, 끄는 칸, 건반). 최대 발음 수도 함께 돌려준다."""
        r.e.panic(); r.r(0.05); r.ks(a["keyswitch"])
        parts, most = [], 0
        for i in range(frames // STEP):
            for on, off, k in plan:
                if off == i:
                    r.e.live_note(r.t, k, 0, False)
            for on, off, k in plan:
                if on == i:
                    r.e.live_note(r.t, k, 100, True)
            parts.append(r.e.render(STEP, 512))
            most = max(most, r.e.tracks()[0].get("active_voices") or 0)
        return np.concatenate(parts), most

    def against(whole, pieces):
        """따로 렌더해 더한 것과의 차(dB, 전체 크기 대비)."""
        return round(rms(whole - np.sum(pieces, axis=0)) - rms(whole), 1)

    p13, narrow = {}, Rig("sfizz", 64)
    for a in arts:
        if reps(a) > 1:
            p13[name(a)] = {"result": "N/A", "reason": "변주가 있어 따로 친 음의 합과 비교할 수 없다"}
            continue
        ks = kset(a)
        n, chords, secs = len(ks), {}, 40 * STEP
        for lab, picks in {"low": ks[:16:4], "mid": ks[n // 2: n // 2 + 16: 4], "high": ks[-16::4], "wide8": ks[:: max(n // 8, 1)][:8]}.items():
            whole, v = play(rig, a, [(0, 20, k) for k in picks], secs)
            chords[lab] = {"keys": list(picks), "residual_db": against(whole, [play(rig, a, [(0, 20, k)], secs)[0] for k in picks]), "peak_dbfs": round(pk(whole), 1), "voices": v}
        up = [(i, n + 8, k) for i, k in enumerate(ks)]  # 모든 건반을 차례로 치고 계속 누르고 있기
        frames = (n + 20) * STEP
        whole, v = play(rig, a, up, frames)
        total = np.zeros_like(whole)
        for one_ in up:
            total += play(rig, a, [one_], frames)[0]
        sweep = {"notes": n, "voices": v, "residual_db": against(whole, [total]), "peak_dbfs": round(pk(whole), 1)}
        runs3 = [[(m * (n + 4) + i, m * (n + 4) + i + 4, k) for i, k in enumerate(ks if m % 2 == 0 else ks[::-1])] for m in range(3)]  # 오르내리기 세 번, 한 음 0.2초. 같은 건반을 누른 채 다시 누르면 한 번 떼기에 둘 다 끊기므로 사이를 네 칸 띄운다
        frames = (3 * n + 30) * STEP
        parts = [play(rig, a, r_, frames) for r_ in runs3]
        whole, v = play(rig, a, sum(runs3, []), frames)
        w64, v64 = play(narrow, a, sum(runs3, []), frames)
        dense = {"notes": 3 * n, "voices": v, "residual_db": against(whole, [p for p, _ in parts]), "voices_per_pass": [q_ for _, q_ in parts], "peak_dbfs": round(pk(whole), 1),
                 "at_64_voices": {"voices": v64, "residual_db": round(rms(w64 - whole) - rms(whole), 1)}}
        res_ = [c["residual_db"] for c in chords.values()] + [sweep["residual_db"]]
        peaks = [c["peak_dbfs"] for c in chords.values()]  # 훑기는 실제 연주에 없는 밀도라 크기는 기록만 한다
        p13[name(a)] = {"result": "FAIL" if max(res_) > -60 else "WARN" if dense["residual_db"] > -60 or max(peaks) > 0 else "PASS",
                        "reason": "voice_limit" if dense["residual_db"] > -60 else "over_0dbfs" if max(peaks) > 0 else None, "chords": chords, "all_keys_held": sweep, "three_passes": dense}
    narrow.e.shutdown()
    out["PE-13"] = {"result": worst_of([v["result"] for v in p13.values() if v["result"] != "N/A"] or ["N/A"]), "polyphony": POLY, "by_keyswitch": p13}

    # PE-12
    info = {"sfizz": rig.info}
    try:
        lq = Rig("liquidsfz")
        info["liquidsfz"] = lq.info
        rows, mism = {}, {}
        gain = {k: statistics.median(v.values()) for k, v in why["fixed_gain_db"].items()}
        offset = gain["liquidsfz"] - gain["sfizz"]
        for a in arts:
            keys = set(kset(a))
            snd = {k for k in range(128) if k not in zone and pk(lq.note(a["keyswitch"], k, 100, 0.4)[0]) >= -60}
            if snd != keys:
                mism[name(a)] = {"only_liquidsfz": spans(snd - keys), "only_sfizz": spans(keys - snd)}
            if reps(a) > 1:
                rows[name(a)] = {"result": "N/A", "reason": "변주가 있는 샘플은 비교하지 않는다"}
                continue
            dl, dt = [], []
            for key in three(a):
                for v in (30, 100):
                    A, B = rig.note(a["keyswitch"], key, v, 1.0)[0], lq.note(a["keyswitch"], key, v, 1.0)[0]
                    dl.append(rms(B) - rms(A) - offset)
                    dt.append(abs(t_at(A, .1) - t_at(B, .1)))
            r = {"rest_db": [round(float(min(dl)), 2), round(float(max(dl)), 2)], "max_t10_diff_ms": round(float(max(dt)), 2)}
            rows[name(a)] = {"result": "WARN" if max(map(abs, dl)) > 1 or r["max_t10_diff_ms"] > 3 else "PASS", **r}
        warn = abs(offset) > 1 or any(r["result"] == "WARN" for r in rows.values())
        out["PE-12"] = {"result": "FAIL" if mism else "WARN" if warn else "PASS", "engine_offset_db": round(offset, 2), "sounding_mismatch": mism, "by_keyswitch": rows}
        if out["PE-12"]["result"] in ("WARN", "FAIL"):
            out["PE-12"]["cause"] = "engine"
    except Exception as ex:  # 이 빌드에 liquidsfz가 없으면 비교할 수 없다
        out["PE-12"] = {"result": "BLOCKED", "reason": str(ex)[:200]}
    rig.e.shutdown()
    return {"tests": out, "engines": {k: {"name": v["engine"], "version": v["engine_version"], "unknown_opcodes": v.get("unknown_opcodes", [])} for k, v in info.items()}, "per_key": raw,
            "cause_evidence": why}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("patch", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--static", action="store_true")
    ap.add_argument("--build", type=Path, default=Path(__file__).resolve().parents[3] / "build" / "native")
    ap.add_argument("--date", default=None)
    ap.add_argument("--note", default=None, help="결과 파일에 남길 설명")
    a = ap.parse_args()
    sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()  # noqa: E731
    st = static_checks(a.patch)
    res = {"schema": "ike.patch_results.v4", "patch_spec_version": SPEC, "date": a.date, "patch": a.patch.name, "patch_sha256": sha(a.patch),
           "script": "docs/ike/tools/ike_patch_probe.py", "script_sha256": sha(__file__),
           "render_conditions": f"offline, {SR} Hz, float32, stereo, 이펙터·지연 보정 끔, 매 음 앞 키스위치 재입력",
           "file_checks": st["tests"], "articulations": st["articulations"]}
    if a.note:
        res["note"] = a.note
    if not a.static:
        r = render_checks(a.patch, st, a.build)
        res["render_checks"], res["engines"], res["per_key"], res["cause_evidence"] = r["tests"], r["engines"], r["per_key"], r["cause_evidence"]
    res["listening"] = {f"LV-0{i}": "미실시" for i in range(1, 8)}
    a.out.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)), encoding="utf-8")
    for part in ("file_checks", "render_checks"):
        print(part, {k: v["result"] for k, v in res.get(part, {}).items()})


if __name__ == "__main__":
    main()
