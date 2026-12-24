#!/usr/bin/env python3
"""팀파니 보충 시험 TP-01~10. 방법과 문턱은 docs/ike/IKE_P2D_TIMPANI_PLAN.md 3장(재기 전에 커밋).

  python docs/ike/tools/ike_timpani_probe.py 음원(.sfz|.sf2|.sf3) --name 이름 --kind hit|roll --out 결과.json [--program 47]
  python docs/ike/tools/ike_timpani_probe.py --wavs 폴더 --name 이름 --out 결과.json     # SFZ가 없는 녹음 묶음(TP-02·04·05와 큰 봉우리)

렌더마다 엔진을 새로 만든다.
"""
import argparse
import hashlib
import json
import re
import sys
import tempfile
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(REPO / "build/native"), str(Path(__file__).resolve().parent)]
import ike_pitch  # noqa: E402

SR, POLY = 48000, 256
KEYS = (42, 46, 49, 52, 54)
tick = lambda s: round(s * 1920)  # noqa: E731  (960 PPQ, 120 BPM)
db = lambda v: float(20 * np.log10(max(float(v), 1e-12)))  # noqa: E731
hz = lambda k: 440 * 2 ** ((k - 69) / 12)  # noqa: E731
cents = lambda a, b: 1200 * float(np.log2(a / b))  # noqa: E731


def rms(x, a, b, sr=SR):
    x = x[int(a * sr):int(b * sr)]
    return db(np.sqrt(np.mean(np.square(x, dtype=np.float64)))) if len(x) else -240.0


def centroid(x, sr=SR):
    s = np.abs(np.fft.rfft(x.mean(axis=1) * np.hanning(len(x)))) ** 2
    return float((np.fft.rfftfreq(len(x), 1 / sr) * s).sum() / max(s.sum(), 1e-30))


def peaks(x, sr=SR, lo=60, hi=700, within=20):
    """60~700 Hz의 봉우리(Hz, 최대에 견준 dB). 센 것부터."""
    m = x.mean(axis=1)
    s = np.abs(np.fft.rfft(m * np.hanning(len(m)), 1 << 19))
    f = np.fft.rfftfreq(1 << 19, 1 / sr)
    w = max(3, int(12 / f[1]))  # 12 Hz 안에서 가장 큰 곳만 봉우리로 센다
    i0, i1 = np.searchsorted(f, [lo, hi])
    top = s[i0:i1].max()
    out = [i for i in range(i0, i1) if s[i] >= top * 10 ** (-within / 20) and s[i] == s[max(0, i - w):i + w + 1].max()]
    return [(round(float(f[i]), 2), round(db(s[i] / top), 1)) for i in sorted(out, key=lambda i: -s[i])][:6]


def envelope(x, sr=SR, win=0.02):
    n = int(sr * win)
    a = x.mean(axis=1)[:len(x) // n * n].reshape(-1, n)
    return np.sqrt((a.astype(np.float64) ** 2).mean(axis=1))


def fall(x, sr=SR):
    """가장 큰 순간부터 -20, -40 dB 아래로 내려가 다시 오르지 않는 때와 소리가 끝나는 때(-60 dB)."""
    e = envelope(x, sr, 0.05)
    p = int(e.argmax())
    late = np.maximum.accumulate(e[::-1])[::-1]
    t = {f"to_{d}db_s": next((round((i - p) * 0.05, 2) for i in range(p, len(e)) if late[i] <= e[p] * 10 ** (d / 20)), None) for d in (-20, -40, -60)}
    return {**t, "length_s": round(len(x) / sr, 2)}


def corr(a, b):
    n = min(len(a), len(b))
    a, b = a[:n].mean(axis=1), b[:n].mean(axis=1)
    return float(a @ b / max(np.linalg.norm(a) * np.linalg.norm(b), 1e-30))


class Src:
    def __init__(s, path, program):
        s.path, s.kind, s.program = path, "sfizz" if path.suffix == ".sfz" else "fluidsynth", program

    def __call__(s, ev, sec, path=None):
        """ev: (초, 종류, 번호, 값). 종류는 on, off, bend."""
        import sonaria_native as sn
        e = sn.Engine(float(SR), 4096, 960)
        t = e.add_track("p", s.kind, str(path or s.path), 0, 0 if s.kind == "sfizz" else s.program, POLY, True)
        order = {"off": 0, "bend": 1, "on": 2}
        e.set_events([(tick(a), t, k, 0, 0, 0, v) if k == "bend" else (tick(a), t, k, 0, n, v) for a, k, n, v in sorted(ev, key=lambda x: (x[0], order[x[1]]))])
        e.play()
        x = np.array(e.render(int(sec * SR) // 64 * 64, 64))
        s.info = e.tracks()[0]["info"]
        return x


def timbre(rows):
    q = [r["ratio"] for r in rows.values()]
    return "음색 변화 있음" if min(q) >= 1.2 else "음량만" if max(q) < 1.05 else "부분"


def tests(r, kind, sfz):
    T = {}
    on = lambda k, v=100, t=0.0: (t, "on", k, v)  # noqa: E731
    rows = {}
    for k in range(41, 58):
        x = r([on(k)], 2.05)[int(.3 * SR):int(2.0 * SR)]
        p, h = peaks(x), ike_pitch.estimate(x.mean(axis=1), SR)
        main_c, harm_c = cents(p[0][0], hz(k)), None if h is None else cents(h["hz"], hz(k))
        agree = harm_c is not None and abs(main_c - harm_c) <= 50
        near = min(p, key=lambda q: abs(cents(q[0], hz(k))))
        rows[k] = {"main_cents": round(main_c, 1), "harmonic_method_cents": None if harm_c is None else round(harm_c, 1), "nearest_peak_cents": round(cents(near[0], hz(k)), 1), "nearest_peak_db": near[1],
                   "partials_vs_main": [[round(f / p[0][0], 3), d] for f, d in p],
                   "result": "판단하지 않음" if not agree else "PASS" if abs(main_c) <= 20 else "WARN" if abs(main_c) <= 35 else "FAIL"}
    res = [v["result"] for v in rows.values()]
    T["TP-01"] = {"result": next(x for x in ("FAIL", "WARN", "판단하지 않음", "PASS") if x in res), "counts": {x: res.count(x) for x in sorted(set(res))}, "keys": rows}
    rows = {}
    for k in KEYS:
        lv = {v: r([on(k, v)], 0.6)[:int(.5 * SR)] for v in (20, 45, 70, 95, 120)}
        c = {v: round(centroid(x)) for v, x in lv.items()}
        rows[k] = {"centroid_hz": c, "rms_db": {v: round(rms(x, 0, .5), 1) for v, x in lv.items()}, "ratio": round(c[120] / c[20], 2)}
    T["TP-02"] = {"result": timbre(rows), "keys": rows}
    rows = {k: round(rms(r([on(k)], 1.6), 1.0, 1.5) - rms(r([on(k), (0.5, "off", k, 0)], 1.6), 1.0, 1.5), 1) for k in KEYS}
    T["TP-03"] = {"result": "뗌으로 멎음" if min(rows.values()) >= 20 else "뗌에 반응 없음" if max(rows.values()) < 3 else "천천히 줄어듦", "level_loss_db": rows}
    T["TP-04"] = {"result": "측정", "keys": {k: fall(r([on(k)], 26.0)) for k in KEYS}}
    rows = {}
    for k in KEYS:
        x = r([z for i in range(4) for z in (on(k, 100, 26.0 * i),)], 104.0) if kind == "roll" else r([on(k, 100, 15.0 * i) for i in range(4)], 60.0)
        n = 26 if kind == "roll" else 15
        s = [x[int(n * i * SR):int((n * i + 1) * SR)] for i in range(4)]
        kinds = []
        for a in s:
            if not any(corr(a, b) >= 0.98 for b in kinds):
                kinds.append(a)
        rows[k] = len(kinds)
    T["TP-05"] = {"result": "기관총 효과 가능" if min(rows.values()) == 1 else "측정", "distinct_waveforms_of_4": rows}
    rows = {}
    for k in KEYS:
        if kind == "roll":
            row = {}
            for v in (64, 110):
                x = r([on(k, v)], 6.0)
                e = envelope(x[int(.5 * SR):int(5.5 * SR)], win=0.005)
                m = np.abs(np.fft.rfft((e / np.convolve(np.pad(e, 100, "edge"), np.ones(201) / 201, "valid") - 1) * np.hanning(len(e))))
                f = np.fft.rfftfreq(len(e), 0.005)
                b = (f >= 3) & (f <= 40)
                row[v] = {"late_minus_early_db": round(rms(x, 2, 3) - rms(x, .3, 1.3), 1), "strongest_ripple_hz": round(float(f[b][m[b].argmax()]), 1)}
            rows[k] = row
        else:
            seq = lambda n: r([on(k, 100, i / 12) for i in range(n)], 2.1)  # noqa: E731, B023
            xs = [seq(n) if n else np.zeros((int(2.1 * SR) // 64 * 64, 2)) for n in range(25)]
            each = [round(rms(xs[n + 1] - xs[n], n / 12, (n + 1) / 12), 1) for n in range(24)]
            rows[k] = {"quietest_db": min(each), "loudest_db": max(each), "late_minus_early_db": round(rms(r([on(k)], 3.1), 2, 3) - rms(r([on(k)], 3.1), .3, 1.3), 1)}
    if kind == "roll":
        ok = all(z["late_minus_early_db"] >= -6 for q in rows.values() for z in q.values())
        T["TP-06"] = {"result": "이어지는 소리" if ok else "부분", "keys": rows}
    else:
        T["TP-06"] = {"result": "반복 가능" if all(q["quietest_db"] >= -60 for q in rows.values()) else "빠짐", "keys": rows}
    rows = {}
    for k in KEYS:
        x, y = r([on(k)], 2.6), r([on(k), (0.5, "bend", 0, 8191)], 2.6)
        rows[k] = round(cents(peaks(y[int(.7 * SR):int(2.5 * SR)])[0][0], peaks(x[int(.7 * SR):int(2.5 * SR)])[0][0]), 1)
    T["TP-07"] = {"result": "측정", "shift_cents": rows}
    if sfz or r.kind == "fluidsynth":
        path, tmp = None, None
        if sfz and "seq_length" in r.path.read_text(errors="replace"):
            t = r.path.read_text(errors="replace")
            head, *groups = re.split(r"(?=<group>)", t)
            keep = [g for g in groups if re.search(r"seq_position=1\b", g)]
            tmp = Path(tempfile.mkstemp(suffix=".sfz", dir=r.path.parent)[1])
            tmp.write_text(re.sub(r"seq_(length|position)=\d+", "", head + "".join(keep)))
            path = tmp
        try:
            rows = {}
            for name, ev in {"두 음": [on(42), on(49)], "세 음": [on(42), on(46), on(52)], "네 음": [on(42), on(46), on(49), on(54)], "울리는 중에 같은 음": [on(46), on(46, 100, 0.5)]}.items():
                mix = r(ev, 2.0, path)
                tot = sum(r([z], 2.0, path).astype(np.float64) for z in ev)
                rows[name] = round(rms(mix - tot, 0, 2) - rms(tot, 0, 2), 1)
        finally:
            if tmp:
                tmp.unlink()
        T["TP-08"] = {"result": "PASS" if max(rows.values()) <= -60 else "FAIL", "pinned_variant": tmp is not None, "diff_vs_sum_db": rows}
    ev = [on(41 + (i * 5) % 17, 30 + (i * 13) % 97, .2 * i) for i in range(20)]
    T["TP-09"] = {"result": "PASS" if np.array_equal(r(ev, 6.0), r(ev, 6.0)) else "FAIL"}
    lv = {k: rms(r([on(k)], 1.0), .1, 1.0) for k in range(36, 61)}
    st = {k: round(lv[k + 1] - lv[k], 2) for k in range(36, 60)}
    w = max(st, key=lambda k: abs(st[k]))
    T["TP-10"] = {"result": "PASS" if abs(st[w]) <= 4 else "WARN" if abs(st[w]) <= 6 else "FAIL", "worst": {"keys": [w, w + 1], "db": st[w]}, "over_4db": {k: v for k, v in st.items() if abs(v) > 4}, "range_db": round(max(lv.values()) - min(lv.values()), 1)}
    return T


def wavs(folder):
    """SFZ가 없는 녹음 묶음. 파일 이름의 v 숫자를 세기 순서로 읽는다."""
    import soundfile as sf
    G = {}
    for p in sorted(folder.rglob("*.wav")):
        m = re.match(r"(.+?)_(hit|roll)_v(\d+)_rr(\d+)", p.stem, re.I)
        x, sr = sf.read(p, always_2d=True)
        a = np.abs(x).max(axis=1)
        st = int(np.argmax(a >= 0.1 * a.max()))
        y = x[st:]
        row = {"v": int(m[3]), "rr": int(m[4]), "sr": sr, "rms_db": round(rms(y, 0, .5, sr), 1), "centroid_hz": round(centroid(y[:int(.5 * sr)], sr)), "start_ms": round(st * 1000 / sr, 1), **fall(y, sr)}
        row["peaks"] = peaks(y[int(.3 * sr):int(2.0 * sr)], sr) if len(y) > .8 * sr else []
        G.setdefault(m[1], []).append((row, y[:sr]))
    out = {}
    for g, L in G.items():
        L.sort(key=lambda z: (z[0]["v"], z[0]["rr"]))
        vs = sorted({z[0]["v"] for z in L})
        c = {v: float(np.mean([z[0]["centroid_hz"] for z in L if z[0]["v"] == v])) for v in vs}
        lv = {v: float(np.mean([z[0]["rms_db"] for z in L if z[0]["v"] == v])) for v in vs}
        f = [z[0]["peaks"][0][0] for z in L if z[0]["peaks"]]
        rr = [corr(a[1], b[1]) for a in L for b in L if a[0]["v"] == b[0]["v"] and a[0]["rr"] < b[0]["rr"]]
        mid = float(np.median(f))
        k = round(69 + 12 * np.log2(mid / 440))
        out[g] = {"files": len(L), "layers": vs, "main_hz": round(mid, 2), "main_spread_cents": round(cents(max(f), min(f)), 1), "nearest_key": k, "cents_from_key": round(cents(mid, hz(k)), 1), "ratio": round(c[vs[-1]] / c[vs[0]], 2),
                  "centroid_hz": {v: round(q) for v, q in c.items()}, "rms_db": {v: round(q, 1) for v, q in lv.items()}, "max_corr_between_rr": round(max(rr), 3) if rr else None,
                  "to_-20db_s": [z[0]["to_-20db_s"] for z in L], "to_-40db_s": [z[0]["to_-40db_s"] for z in L], "length_s": [z[0]["length_s"] for z in L]}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("patch", type=Path, nargs="?")
    ap.add_argument("--wavs", type=Path)
    ap.add_argument("--name", required=True)
    ap.add_argument("--kind", choices=("hit", "roll"), default="hit")
    ap.add_argument("--program", type=int, default=47)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()  # noqa: E731
    res = {"schema": "ike.timpani_probe.v1", "date": "2026-12-24", "plan": "docs/ike/IKE_P2D_TIMPANI_PLAN.md 3장", "name": a.name, "script": "docs/ike/tools/ike_timpani_probe.py", "script_sha256": sha(__file__), "listening": "미실시"}
    if a.wavs:
        F = sorted(a.wavs.rglob("*.wav"))
        res |= {"files": len(F), "files_sha256": hashlib.sha256("".join(sha(p) for p in F).encode()).hexdigest(), "groups": wavs(a.wavs)}
        q = {k: {"ratio": v["ratio"]} for k, v in res["groups"].items()}
        res["tests"] = {"TP-02": {"result": timbre(q)}}
    else:
        r = Src(a.patch, a.program)
        res |= {"patch": a.patch.name, "patch_sha256": sha(a.patch), "render_conditions": f"offline, {SR} Hz, 동시 발음 {POLY}, 렌더마다 새 엔진", "tests": tests(r, a.kind, r.kind == "sfizz")}
        res["engine"] = {k: r.info[k] for k in ("engine", "engine_version", "unknown_opcodes")}
        if r.kind == "fluidsynth":
            res["preset"] = next((n for k, n in r.info["presets"] if k == a.program), None)
    a.out.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)), encoding="utf-8")
    print(a.name, {k: v["result"] for k, v in res["tests"].items()})


if __name__ == "__main__":
    main()
