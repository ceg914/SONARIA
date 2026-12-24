#!/usr/bin/env python3
"""피아노 보충 시험 PP-01~12와, SF2·SF3에 쓰는 PE-01·02·04·05·09. 방법과 문턱은 docs/ike/IKE_P2C_PIANO_PLAN.md 3장(재기 전에 커밋).

  python docs/ike/tools/ike_piano_probe.py 음원(.sfz|.sf2|.sf3) --name 이름 --out 결과.json [--no-release 릴리스를_뺀.sfz]

렌더마다 엔진을 새로 만든다. 라운드 로빈과 페달 상태가 앞 렌더에서 넘어오지 않게 하려는 것이다.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(REPO / "build/native"), str(Path(__file__).resolve().parent)]
import ike_pitch  # noqa: E402
import sonaria_native as sn  # noqa: E402
from ike_patch_probe import parse_sfz  # noqa: E402

SR, POLY = 48000, 256
KEYS = (36, 48, 60, 72)
tick = lambda s: round(s * 1920)  # noqa: E731  (960 PPQ, 120 BPM)
db = lambda v: float(20 * np.log10(max(float(v), 1e-12)))  # noqa: E731


def rms(x, a, b):
    x = x[int(a * SR):int(b * SR)]
    return db(np.sqrt(np.mean(np.square(x, dtype=np.float64)))) if len(x) else -240.0


def centroid(x):
    s = np.abs(np.fft.rfft(x.mean(axis=1) * np.hanning(len(x)))) ** 2
    f = np.fft.rfftfreq(len(x), 1 / SR)
    return float((f * s).sum() / max(s.sum(), 1e-30))


class Src:
    def __init__(s, path, poly=POLY):
        s.path, s.kind, s.poly, s.voices = path, "sfizz" if path.suffix == ".sfz" else "fluidsynth", poly, 0

    def __call__(s, ev, sec, path=None):
        """ev: (초, 종류, 번호, 값). 종류는 on, off, cc."""
        e = sn.Engine(float(SR), 4096, 960)
        t = e.add_track("p", s.kind, str(path or s.path), 0, 0, s.poly, True)
        order = {"off": 0, "cc": 1, "on": 2}
        e.set_events([(tick(a), t, k, 0, n, v) for a, k, n, v in sorted(ev, key=lambda x: (x[0], order[x[1]]))])
        e.play()
        x = np.array(e.render(int(sec * SR) // 64 * 64, 64))
        s.info = e.tracks()[0]["info"]
        return x


def note(k, v=90, on=0.05, off=0.55, more=()):
    return [(on, "on", k, v), *([(off, "off", k, 0)] if off is not None else []), *more]


def pedals(r):
    out, T0 = {}, 0.55
    ped = (0.0, "cc", 64, 127)
    a, b, c = ({k: r(note(k, off=o, more=m), 2.2) for k in KEYS} for o, m in ((T0, ()), (T0, (ped,)), (None, ())))
    lv = lambda d: {k: round(rms(x, T0 + 1.0, T0 + 1.5), 2) for k, x in d.items()}  # noqa: E731
    A, B, C = lv(a), lv(b), lv(c)
    ok = all(B[k] - A[k] >= 20 and abs(B[k] - C[k]) <= 3 for k in KEYS)
    out["PP-01"] = {"result": "지원" if ok else "없음" if all(abs(B[k] - A[k]) < 1 for k in KEYS) else "부분", "no_pedal_db": A, "pedal_db": B, "held_db": C}
    up = {k: r(note(k, more=(ped, (T0 + 1.5, "cc", 64, 0))), 3.6) for k in KEYS}
    stay = {k: r(note(k, more=(ped,)), 3.6) for k in KEYS}
    d = {k: round(rms(stay[k], T0 + 2.5, T0 + 3.0) - rms(up[k], T0 + 2.5, T0 + 3.0), 1) for k in KEYS}
    out["PP-02"] = {"result": "지원" if all(v >= 20 for v in d.values()) else "부분", "drop_db": d}
    lvl = {v: round(rms(r(note(60, more=((0.0, "cc", 64, v),)), 2.2), T0 + 1.0, T0 + 1.5), 2) for v in (0, 32, 63, 64, 96, 127)}
    mid = [x for x in lvl.values() if lvl[0] + 1 < x < lvl[127] - 1]
    out["PP-03"] = {"result": "연속" if len({round(x) for x in mid}) >= 1 else "켜고 끄기", "level_db": lvl}
    # 소스테누토
    A48 = [(0.05, "on", 48, 90), (0.55, "off", 48, 0)]
    B60 = [(0.8, "on", 60, 90), (1.3, "off", 60, 0)]
    s = (0.4, "cc", 66, 127)
    x1, y1, x2, y2 = r(A48 + [s], 3), r(A48, 3), r([s] + B60, 3), r(B60, 3)
    held = rms(x1, 1.55, 2.05) - rms(y1, 1.55, 2.05)
    new = rms(x2, 2.3, 2.8) - rms(y2, 2.3, 2.8)
    both = r(A48 + [s] + B60, 3)
    out["PP-04"] = {"result": "지원" if held >= 20 and abs(new) <= 3 else "없음" if abs(held) < 1 and abs(new) < 1 else "부분",
                    "held_before_pedal_gain_db": round(held, 1), "struck_after_pedal_gain_db": round(new, 1), "sum_check_db": round(rms(both - x1 - x2, 0, 3), 1)}
    # 소프트
    rows, same = {}, True
    for k in KEYS:
        p, q = r(note(k), 1.0), r(note(k, more=((0.0, "cc", 67, 127),)), 1.0)
        same &= bool(np.array_equal(p, q))
        w = slice(int(0.05 * SR), int(0.55 * SR))
        rows[k] = {"level_change_db": round(rms(q, 0.05, 0.55) - rms(p, 0.05, 0.55), 2), "centroid_change_pct": round(100 * (centroid(q[w]) / centroid(p[w]) - 1), 1)}
    eff = all(v["level_change_db"] <= -1 or abs(v["centroid_change_pct"]) >= 3 for v in rows.values())
    out["PP-05"] = {"result": "없음" if same else "지원" if eff else "부분", "keys": rows}
    # 공명
    rows, same = {}, True
    for k in KEYS:
        p, q = r(note(k, off=None), 1.55), r(note(k, off=None, more=(ped,)), 1.55)
        same &= bool(np.array_equal(p, q))
        rows[k] = {"diff_vs_note_db": round(rms(p - q, 0.05, 1.55) - rms(p, 0.05, 1.55), 1), "level_change_db": round(rms(q, 0.05, 1.55) - rms(p, 0.05, 1.55), 2)}
    out["PP-06"] = {"result": "없음" if same or all(v["diff_vs_note_db"] <= -60 for v in rows.values()) else "있음", "keys": rows}
    return out


def release(r, norel):
    if norel is None:
        return {"result": "없음", "why": "release 영역이 없음(SF2·SF3는 이 방식의 영역이 없음)"}
    rows = {}
    for k in KEYS:
        ev = note(k)
        rows[k] = round(rms(r(ev, 1.1) - r(ev, 1.1, norel), 0.55, 1.05), 1)
    return {"result": "소리 남" if all(v > -60 for v in rows.values()) else "부분" if any(v > -60 for v in rows.values()) else "없음", "release_part_dbfs": rows}


def rest(r, lo, hi):
    out = {}
    d = {k: round(rms(r(note(k, off=None), 0.86), 0.65, 0.85) - rms(r(note(k, off=0.35), 0.86), 0.65, 0.85), 2) for k in range(60, min(hi, 108) + 1)}
    un = next((k for k in d if all(d[j] <= 1 for j in d if j >= k)), None)
    out["PP-08"] = {"result": "측정", "undamped_from_key": un, "damping_db": d}
    ks = list(range(max(36, lo), min(96, hi) + 1))
    ped, end = (0.0, "cc", 64, 127), 0.05 + 0.15 * 61 + 1
    ev = lambda i, k: [(0.05 + 0.15 * i, "on", k, 90), (0.15 + 0.15 * i, "off", k, 0)]  # noqa: E731
    mix = r([ped] + [x for i, k in enumerate(ks) for x in ev(i, k)], end)
    tot = sum(r([ped] + ev(i, k), end).astype(np.float64) for i, k in enumerate(ks))
    diff = rms(mix - tot, 0, end) - rms(tot, 0, end)
    out["PP-09"] = {"result": "PASS" if diff <= -60 else "FAIL", "diff_vs_sum_db": round(diff, 1), "notes": len(ks), "polyphony_requested": r.poly, "peak_dbfs": round(db(np.abs(mix).max()), 1)}
    rows = {}
    for k in (36, 60, 84):
        rows[k] = {v: {"centroid_hz": round(centroid(x[int(.05 * SR):int(.55 * SR)])), "rms_db": round(rms(x, .05, .55), 1)} for v in (20, 45, 70, 95, 120) for x in [r(note(k, v), 0.6)]}
    q = [rows[k][120]["centroid_hz"] / rows[k][20]["centroid_hz"] for k in rows]
    out["PP-10"] = {"result": "음색 변화 있음" if min(q) >= 1.2 else "음량만" if max(q) < 1.05 else "부분", "centroid_ratio_120_vs_20": [round(x, 2) for x in q], "keys": rows}
    rows = {}
    for k in KEYS:
        seq = [[(0.05 + .125 * i, "on", k, 90), (0.11 + .125 * i, "off", k, 0)] for i in range(8)]
        xs = [r([ped] + sum(seq[:n], []), 1.3) for n in range(9)]
        rows[k] = [round(rms(xs[n + 1] - xs[n], 0.05 + .125 * n, 0.175 + .125 * n), 1) for n in range(8)]
    out["PP-11"] = {"result": "PASS" if all(v >= -60 for x in rows.values() for v in x) else "FAIL", "each_note_dbfs": rows}
    rows = {}
    for k in (24, 36, 48, 60, 72, 84, 96):
        x = np.abs(r(note(k, off=None), 30.0)).max(axis=1)
        e = np.array([x[i:i + 2400].max() for i in range(0, len(x), 2400)])
        t = lambda dd: next((round(i * .05, 2) for i in range(int(e.argmax()), len(e)) if (e[i:] <= e.max() * 10 ** (dd / 20)).all()), None)  # noqa: E731
        rows[k] = {"to_-20db_s": t(-20), "to_-40db_s": t(-40), "to_-60db_s": t(-60)}
    out["PP-12"] = {"result": "측정", "keys": rows}
    return out


def basic(r):
    """명세 4판의 문턱을 그대로 쓰는 시험. SF2·SF3에만 돌린다."""
    full = {k: r(note(k, 100, on=0.0, off=None), 1.5) for k in range(0, 128)}
    pk = {k: db(np.abs(x).max()) for k, x in full.items()}
    on = [k for k in full if pk[k] >= -60]
    hole = [k for k in range(on[0], on[-1]) if k not in on]
    bad = {k: None if (f := ike_pitch.estimate(x[int(.3 * SR):int(1.0 * SR)].mean(axis=1), SR)) is None else round(1200 * np.log2(f["hz"] / (440 * 2 ** ((k - 69) / 12))), 1) for k in on for x in [full[k]]}
    worst = max((abs(v) if v is not None else 9999) for v in bad.values())
    out = {"PE-01": {"result": "FAIL" if hole else "측정", "sounding": [on[0], on[-1]], "holes": hole, "note": "SF2의 영역 목록과 대조하지 않음. 소리 나는 건반만 적음"},
           "PE-02": {"result": "PASS" if worst <= 20 else "WARN" if worst <= 35 else "FAIL", "over_20_cents": {k: v for k, v in bad.items() if v is None or abs(v) > 20}}}
    rows = {}
    for k in (36, 60, 84):
        lv = [rms(r(note(k, v, on=0.0, off=None), 1.0), 0, 1.0) for v in range(8, 128, 7)]
        rows[k] = {"max_drop_db": round(max(a - b for a, b in zip(lv, lv[1:])), 2), "max_step_db": round(max(b - a for a, b in zip(lv, lv[1:])), 2), "range_db": round(lv[-1] - lv[0], 1)}
    out["PE-04"] = {"result": "FAIL" if any(x["max_drop_db"] > 1 for x in rows.values()) else "WARN" if any(x["range_db"] < 12 or x["max_step_db"] > 6 for x in rows.values()) else "PASS", "keys": rows}
    t10 = {k: float(np.argmax(a >= 0.1 * a.max()) * 1000 / SR) for k in on if 21 <= k <= 108 for a in [np.abs(full[k][:int(.3 * SR)]).max(axis=1)]}
    m = float(np.median(list(t10.values())))
    out["PE-05"] = {"result": "A" if m <= 20 else "B" if m <= 50 else "C", "median_ms": round(m, 1), "max_ms": round(max(t10.values()), 1)}
    lv = {k: rms(full[k], .1, 1.0) for k in on if 21 <= k <= 108}
    st = {k: round(lv[k + 1] - lv[k], 2) for k in lv if k + 1 in lv}
    w = max(st, key=lambda k: abs(st[k]))
    out["PE-09"] = {"result": "PASS" if abs(st[w]) <= 4 else "WARN" if abs(st[w]) <= 6 else "FAIL", "worst": {"keys": [w, w + 1], "db": st[w]}, "range_db": round(max(lv.values()) - min(lv.values()), 1), "over_4db": {k: v for k, v in st.items() if abs(v) > 4}}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("patch", type=Path)
    ap.add_argument("--name", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--no-release", type=Path)
    a = ap.parse_args()
    sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()  # noqa: E731
    r = Src(a.patch)
    lo, hi = 21, 108
    if r.kind == "sfizz":
        R, _ = parse_sfz(a.patch)
        lo, hi = min(int(x["lokey"]) for x in R if "lokey" in x and int(x["lokey"]) >= 0), max(int(x["hikey"]) for x in R if "hikey" in x)
    res = {"schema": "ike.piano_probe.v1", "date": "2026-12-24", "plan": "docs/ike/IKE_P2C_PIANO_PLAN.md 3장", "name": a.name, "patch": a.patch.name, "patch_sha256": sha(a.patch),
           "script": "docs/ike/tools/ike_piano_probe.py", "script_sha256": sha(__file__), "render_conditions": f"offline, {SR} Hz, 동시 발음 {POLY}, velocity 90, 렌더마다 새 엔진", "file_key_range": [lo, hi]}
    t = pedals(r)
    t["PP-07"] = release(r, a.no_release)
    t |= rest(r, lo, hi)
    if r.kind == "fluidsynth":
        t |= basic(r)
    i = r.info
    res["engine"], res["tests"], res["listening"] = {"engine": i["engine"], "engine_version": i["engine_version"], "unknown_opcodes": i["unknown_opcodes"], "preset": next((n for k, n in i["presets"] if k == 0), None)}, dict(sorted(t.items())), "미실시"
    a.out.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)), encoding="utf-8")
    print(a.name, {k: v["result"] for k, v in res["tests"].items()})


if __name__ == "__main__":
    main()
