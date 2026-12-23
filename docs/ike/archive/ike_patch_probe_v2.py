#!/usr/bin/env python3
"""SFZ 패치의 파일 검사(PF-*)와 렌더 시험(PE-*). 기준: docs/ike/IKE_PATCH_VALIDATION_SPEC.md 2판.

1판 도구는 docs/ike/archive/ike_patch_probe_v1.py에 그대로 있다(플루트의 정식 결과는 1판).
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
from pathlib import Path

SR = 48000
SPEC = "2"
SHORT_S = 1.5  # 샘플 길이의 중앙값이 이보다 짧으면 "짧은 음"(기준 1장)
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
                         "round_robin": any("seq_position" in r for r in a["regions"]),
                         "sample_seconds": [round(min(ds), 2), round(max(ds), 2)] if ds else None,
                         "class": None if not ds else "short" if statistics.median(ds) <= SHORT_S else "sustain"})
    names = " ".join(str(r["_wav"].name) for r in regions) + " " + " ".join(str(a["label"]) for a in arts.values())
    tech = {t: bool(re.search(p, names, re.I)) for t, p in {
        "staccato": "stac", "vibrato": r"(?<!non-)vib", "legato": "legato|_leg", "flutter_tongue": "flutter|frull|flz",
        "double_tongue": "double|dbl", "triple_tongue": "triple|trpl", "harmonics": "harm", "multiphonics": "multiph"}.items()}
    union = sorted(playing)
    default = next((note_to_midi(r["sw_default"]) for r in regions if "sw_default" in r), None)
    silent_in_union = {str(a["keyswitch"]): spans(set(union) - {k for lo, hi in a["key_spans"] for k in range(lo, hi + 1)}) for a in out_arts}
    lic = [p.name for p in root.glob("*") if p.name.lower().startswith(("license", "readme"))]
    res = {
        "PF-01": {"result": "FAIL" if missing else "PASS", "samples": len(durations), "missing": missing},
        "PF-02": {"result": "WARN" if any(silent_in_union.values()) else "PASS", "union": spans(union), "keys_missing_per_keyswitch": silent_in_union},
        "PF-03": {"result": "FAIL" if ks_zone & playing else ("PASS" if ks_zone else "N/A"), "keyswitch_zone": spans(ks_zone), "default": default},
        "PF-04": {"result": "FAIL" if any(a["velocity_gap_keys"] for a in out_arts) else "PASS"},
        "PF-05": {"result": "측정", "random": {str(a["keyswitch"]): a["random_ranges"] for a in out_arts}, "round_robin": any(a["round_robin"] for a in out_arts)},
        "PF-06": {"result": "측정", "loop_opcodes": [o for o in opcodes if o.startswith("loop")], "wav_with_smpl_loop": sum(1 for d in durations.values() if d["loops"])},
        "PF-07": {"result": "측정", "opcodes": opcodes, "cc_opcodes": [o for o in opcodes if re.search(r"cc\d*$|cc\d", o)], "trigger_opcode": "trigger" in opcodes},
        "PF-08": {"result": "측정", "techniques_named": tech},
        "PF-09": {"result": "측정", "files": lic},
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
    import sonaria_native as sn

    why = cause.analyse(sfz, st, sn)

    def with_cause(test, rows):
        """WARN·FAIL인 키스위치에 원인을 적는다. 판정은 바꾸지 않는다."""
        for ks, r in rows.items():
            if r["result"] in ("WARN", "FAIL"):
                c = why["by_keyswitch"].get(ks, {}).get("cause", {}).get(test, "unknown")
                r["cause"] = c[r["reason"]] if isinstance(c, dict) else c
        return rows

    db = lambda v: float(20 * np.log10(max(float(v), 1e-12)))  # noqa: E731
    rms = lambda x: db(np.sqrt(np.mean(np.square(x, dtype=np.float64)))) if len(x) else -240.0  # noqa: E731
    pk = lambda x: db(np.abs(x).max()) if len(x) else -240.0  # noqa: E731
    zone = {k for lo, hi in st["tests"]["PF-03"]["keyswitch_zone"] for k in range(lo, hi + 1)}
    arts = st["articulations"]

    class Rig:
        def __init__(s, kind):
            s.e = sn.Engine(float(SR), 4096, 960)
            s.t = s.e.add_track("p", kind, str(sfz), 0, 0, 64, True)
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

    def reps(a):  # 기준 1장: 무작위 요소가 있으면 5회 이상 반복
        return 8 if a["random_ranges"] else 1

    def level(a, key, vel, sec=1.0):
        return float(np.mean([rms(rig.note(a["keyswitch"], key, vel, sec)[0][int(0.1 * SR):SR]) for _ in range(reps(a))]))

    def onset(a, key, vel):
        return float(np.median([t_at(rig.note(a["keyswitch"], key, vel, 0.35)[0], 0.1) for _ in range(reps(a))]))

    out, raw = {}, {}
    name = lambda a: str(a["keyswitch"])  # noqa: E731

    # PE-01·02·05·09를 한 번의 훑기로
    p01, p02, p05, p09 = {}, {}, {}, {}
    for a in arts:
        keys, silent_bad, loud_bad, cents, t10, lev = set(kset(a)), [], [], {}, {}, {}
        for key in range(128):
            if key in zone:
                continue
            x, _ = rig.note(a["keyswitch"], key, 100, 1.5 if key in keys else 0.5)
            p = pk(x)
            if key in keys:
                if p < -60:
                    silent_bad.append(key)
                    continue
                act = np.nonzero(np.abs(x).max(axis=1) > 10 ** ((p - 30) / 20))[0]
                seg = x[int(0.3 * SR): min(int(1.0 * SR), int(act[-1]))]
                short = len(seg) < 0.2 * SR
                f = estimate_f0(seg if not short else x[int(0.05 * SR):int(act[-1])])
                if f:
                    cents[key] = (round(1200 * np.log2(f / (440 * 2 ** ((key - 69) / 12))), 1), short)
                t10[key] = onset(a, key, 100) if reps(a) > 1 else t_at(x, 0.1)
                lev[key] = round(level(a, key, 100) if reps(a) > 1 else rms(x[int(0.1 * SR):SR]), 2)
            elif p >= -90:
                loud_bad.append(key)
        p01[name(a)] = {"should_sound_but_silent": silent_bad, "should_be_silent_but_sounds": loud_bad, "sounding": spans(keys - set(silent_bad))}
        full = {k: c for k, (c, s) in cents.items() if not s}
        worst = max((abs(c) for c in full.values()), default=None)
        p02[name(a)] = {"result": "측정" if not full else "PASS" if worst <= 20 else "WARN" if worst <= 35 else "FAIL",
                        "keys_judged": len(full), "median_cents": round(float(np.median(list(full.values()))), 1) if full else None,
                        "worst_abs_cents": worst, "over_20": {str(k): c for k, c in full.items() if abs(c) > 20},
                        "short_note_keys": len(cents) - len(full), "short_worst_abs_cents": max((abs(c) for c, s in cents.values() if s), default=None)}
        if len(lev) < 2:  # 소리 나는 건반이 없거나 하나뿐: PE-01이 불합격이고, 여기서는 잴 것이 없다
            p05[name(a)] = p09[name(a)] = {"result": "BLOCKED", "reason": f"소리 나는 건반 {len(lev)}개"}
            continue
        soft = [t for t in (onset(a, k, 40) for k in sorted(t10)) if t is not None]
        md, ms = float(np.median(list(t10.values()))), float(np.median(soft)) if soft else float("inf")
        p05[name(a)] = {"grade": "A" if md <= 20 else "B" if md <= 50 else "C", "median_t10_ms_vel100": round(md, 1), "median_t10_ms_vel40": round(ms, 1),
                        "grade_vel40": "A" if ms <= 20 else "B" if ms <= 50 else "C", "range_ms_vel100": [round(min(t10.values()), 1), round(max(t10.values()), 1)],
                        "result": "WARN" if abs(md - ms) > 30 else "측정"}
        ks_ = sorted(lev)
        diffs = {f"{i}-{j}": round(abs(lev[i] - lev[j]), 2) for i, j in zip(ks_, ks_[1:]) if j == i + 1}
        wd = max(diffs.values(), default=0.0)
        p09[name(a)] = {"result": "PASS" if wd <= 4 else "WARN" if wd <= 6 else "FAIL", "worst_adjacent_db": wd,
                        "over_4db": {k: v for k, v in diffs.items() if v > 4}, "total_spread_db": round(max(lev.values()) - min(lev.values()), 2)}
        raw[name(a)] = {"level_db_vel100": lev, "cents": {k: c for k, (c, _) in cents.items()}, "t10_ms_vel100": {k: round(v, 1) for k, v in t10.items()}}
    worst_of = lambda rs: next((w for w in ("FAIL", "BLOCKED", "WARN", "PASS", "측정") if w in rs), "측정")  # noqa: E731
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
        variants = [rig.note(a["keyswitch"], mid, 100, 0.4)[0] for _ in range(12 if a["random_ranges"] else 1)]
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
            x, y = rig.note(a["keyswitch"], key, 100, 0.8, 4.0)
            peak = np.abs(x).max()
            z = np.abs(y).max(axis=1)
            idx = np.nonzero(z > peak * 1e-3)[0]
            full = np.concatenate([x, y]); n0 = len(x); d = np.abs(np.diff(full, axis=0)).max(axis=1)
            ref = d[n0 - int(0.2 * SR): n0 - int(0.005 * SR)].max()
            at = d[n0 - int(0.005 * SR): n0 + int(0.005 * SR)].max()
            rows[str(key)] = {"attack_t10_t90_ms": round(t_at(x, 0.9, 0.8) - t_at(x, 0.1, 0.8), 1), "release_to_-60db_ms": round(float(idx[-1]) * 1000 / SR, 1) if len(idx) else 0.0,
                              "release_click_ratio": round(float(at / ref), 2) if ref > 0 else None}
        p06[name(a)] = {"result": "WARN" if any((r["release_click_ratio"] or 0) > 4 for r in rows.values()) else "측정", "keys": rows}
    out["PE-06"] = {"result": worst_of([v["result"] for v in p06.values()]), "by_keyswitch": p06}

    # PE-07
    looped = bool(st["tests"]["PF-06"]["loop_opcodes"]) or st["tests"]["PF-06"]["wav_with_smpl_loop"] > 0
    p07 = {}
    for a in arts:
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
        p07[name(a)] = {"result": "PASS" if all(r["ok"] for r in rows.values()) else "FAIL", "keys": rows}
    out["PE-07"] = {"result": worst_of([v["result"] for v in p07.values()]), "looped": looped, "by_keyswitch": with_cause("PE-07", p07)}

    # PE-08
    def repeat(a, key, gap):
        rig.e.panic(); rig.r(0.05); rig.ks(a["keyswitch"])
        segs = []
        for _ in range(8):
            rig.e.live_note(rig.t, key, 100, True); x1 = rig.r(gap * 0.7)
            rig.e.live_note(rig.t, key, 0, False); segs.append(np.concatenate([x1, rig.r(gap * 0.3)]))
        lv, uniq = [rms(s) for s in segs], []
        for s in segs:
            if all(corr(s, u) < 0.98 for u in uniq):
                uniq.append(s)
        return {"sounded": sum(v > -60 for v in lv), "spread_db": round(max(lv) - min(lv), 2), "distinct_waveforms": len(uniq)}

    p08 = {}
    for a in arts:
        rows, shortest = {}, {}
        for key in three(a):
            for gap in (0.125, 0.1875, 0.25, 0.375, 0.5):
                r = repeat(a, key, gap)
                if gap in (0.125, 0.5):
                    rows[f"{key}@{int(gap * 1000)}ms"] = r
                if r["sounded"] == 8:
                    shortest.setdefault(str(key), int(gap * 1000))
        judged = [r for k, r in rows.items() if k.endswith("@500ms") or a["class"] == "short"]
        reason = ("not_sounding" if any(r["sounded"] < 8 for r in judged) else "uneven" if any(r["spread_db"] > 3 for r in judged)
                  else "same_waveform" if any(k.endswith("@500ms") and r["distinct_waveforms"] == 1 for k, r in rows.items()) else None)
        p08[name(a)] = {"result": "FAIL" if reason == "not_sounding" else "WARN" if reason else "PASS", "reason": reason, "class": a["class"], "min_repeat_ms": {str(k): shortest.get(str(k)) for k in three(a)}, "notes": rows}
    out["PE-08"] = {"result": worst_of([v["result"] for v in p08.values()]), "by_keyswitch": with_cause("PE-08", p08)}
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
    stress = drop.run(sfz, build, "sfizz", truth=True)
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
    wait = min(max(5.0, max(float(r.get("ampeg_release", 0)) for r in st["_regions"]) + 1.0), 30.0)
    tail = rig.r(wait)
    end = pk(tail[-SR // 2:])
    tr = rig.e.tracks()[0]
    voices = next((tr[k] for k in ("active_voices", "voices") if k in tr), None)
    out["PE-11"] = {"result": "PASS" if end < -90 and voices in (0, None) else "FAIL", "waited_s": wait, "tail_peak_dbfs": round(end, 1), "voices": voices}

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
            if a["random_ranges"]:
                rows[name(a)] = {"result": "N/A", "reason": "무작위 샘플은 비교하지 않는다"}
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
    res = {"schema": "ike.patch_results.v2", "patch_spec_version": SPEC, "date": a.date, "patch": a.patch.name, "patch_sha256": sha(a.patch),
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
