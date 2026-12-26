#!/usr/bin/env python3
"""금관 보충 시험 BP-01~09. 방법과 문턱은 docs/ike/IKE_P2E1_BRASS_PLAN.md 3장(재기 전에 커밋).

  python docs/ike/tools/ike_brass_probe.py 음원(.sfz|.sf2|.sf3) --inst trumpet|horn --name 이름 --out 결과.json [--program 56] [--open 열린소리.sfz|--open-program 56]
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ike_pitch  # noqa: E402
from ike_timpani_probe import POLY, SR, Src as Base, centroid, cents, corr, db, envelope, hz, rms, tick, timbre  # noqa: E402

KEYS = {"trumpet": (58, 63, 68, 73, 79), "horn": (48, 53, 58, 63, 70), "trombone": (43, 48, 53, 58, 62), "tuba": (32, 38, 44, 50, 57), "double_bass": (29, 35, 41, 48, 55)}
SPAN = {"trumpet": (52, 84), "horn": (41, 77), "trombone": (40, 70), "tuba": (29, 62), "double_bass": (28, 60)}


class Src(Base):
    def __call__(s, ev, sec):
        """ev: (초, 종류, 번호, 값). 종류는 on, off, cc."""
        import sonaria_native as sn
        e = sn.Engine(float(SR), 4096, 960)
        t = e.add_track("p", s.kind, str(s.path), 0, 0 if s.kind == "sfizz" else s.program, POLY, True)
        order = {"off": 0, "cc": 1, "on": 2}
        e.set_events([(tick(a), t, k, 0, n, v) for a, k, n, v in sorted(ev, key=lambda x: (x[0], order[x[1]]))])
        e.play()
        x = np.array(e.render(int(sec * SR) // 64 * 64, 64))
        s.info = e.tracks()[0]["info"]
        return x


def t10(x):
    """첫 300 ms의 가장 큰 값에서 20 dB 아래에 처음 닿는 때(ms)."""
    a = np.abs(x[:int(.3 * SR)]).max(axis=1)
    return round(float(np.argmax(a >= a.max() / 10)) / SR * 1000, 1)


NA = "해당 없음"  # 짧은 소리(--short). P2-E2에서 재기 전에 더함(TD-67)


def tests(r, inst, opened, short=False):
    on = lambda k, v=100, t=0.0: (t, "on", k, v)  # noqa: E731
    keys, T = KEYS[inst], {}
    body = lambda x: x[int(.2 * SR):SR]  # noqa: E731
    rows = {}
    for k in keys:
        lv = {v: body(r([on(k, v)], 1.05)) for v in (20, 45, 70, 95, 120)}
        c = {v: round(centroid(x)) for v, x in lv.items()}
        rows[k] = {"centroid_hz": c, "rms_db": {v: round(rms(x, 0, .8), 1) for v, x in lv.items()}, "ratio": round(c[120] / max(c[20], 1), 2)}
    T["BP-01"] = {"result": timbre(rows), "keys": rows}
    cc = {}
    for n in () if short else (11, 7, 1):
        rows = {}
        for k in keys:
            a, b = (r([(0.0, "cc", n, 127), on(k)] + e, 2.05)[int(1.5 * SR):int(2 * SR)] for e in ([], [(1.0, "cc", n, 40)]))
            rows[k] = {"drop_db": round(rms(a, 0, .5) - rms(b, 0, .5), 1), "centroid_ratio": round(centroid(b) / max(centroid(a), 1), 2)}
        q = [abs(v["drop_db"]) for v in rows.values()]
        cc[f"CC{n}"] = {"result": "반응" if min(q) >= 6 else "반응 없음" if max(q) < .5 else "약함", "keys": rows}
    T["BP-02"] = {"result": NA if short else {k: v["result"] for k, v in cc.items()}, **cc}
    rows = {}
    for k in keys:
        x = r([on(k)], 20.0)
        d = rms(x, 15, 18) - rms(x, 2, 4)
        e = envelope(x, win=.05)
        late = np.maximum.accumulate(e[::-1])[::-1]
        rows[k] = {"early_db": round(rms(x, 2, 4), 1), "late_minus_early_db": round(d, 1), "to_minus20db_s": next((round(i * .05, 2) for i in range(int(e.argmax()), len(e)) if late[i] <= e.max() / 10), None)}
    T["BP-03"] = {"result": NA if short else "이어짐" if all(abs(v["late_minus_early_db"]) <= 6 and v["early_db"] > -80 for v in rows.values()) else "끝까지 이어지지 않음", "keys": rows}
    if opened:
        rows = {}
        for k in keys:
            a, b = body(opened([on(k)], 1.05)), body(r([on(k)], 1.05))
            rows[k] = {"centroid_ratio": round(centroid(b) / max(centroid(a), 1), 2), "level_db": round(rms(b, 0, .8) - rms(a, 0, .8), 1)}
        n = max(sum(v["centroid_ratio"] >= 1.15 for v in rows.values()), sum(v["centroid_ratio"] <= .87 for v in rows.values()))
        T["BP-04"] = {"result": "차이 있음" if n >= 4 else "고르지 않음", "open": opened.path.name, "open_program": opened.program, "keys": rows}
    rows = {}
    for k in () if short else keys:
        a, b = [on(k), (.55, "off", k, 0)], [on(k + 2, 100, .5), (1.0, "off", k + 2, 0)]
        both, mix = r(a + b, 1.5), r(a, 1.5) + r(b, 1.5)
        rows[k] = round(db(np.sqrt(np.mean((both - mix) ** 2))) - db(np.sqrt(np.mean(both ** 2))), 1)
    T["BP-05"] = {"result": NA if short else "레가토 전환 없음(두 음을 겹칠 뿐)" if max(rows.values()) <= -60 else "겹친 것과 다름", "difference_db": rows}
    if r.kind == "fluidsynth":
        rows = {}
        for k in keys:
            h = ike_pitch.estimate(r([on(k)], 1.35)[int(.3 * SR):int(1.3 * SR)].mean(axis=1), SR)
            c = None if h is None else cents(h["hz"], hz(k))
            rows[k] = {"cents": None if c is None else round(c, 1), "result": "판단하지 않음" if c is None or abs(c) > 600 else "PASS" if abs(c) <= 20 else "WARN" if abs(c) <= 35 else "FAIL"}
        res = [v["result"] for v in rows.values()]
        T["BP-06"] = {"result": next(x for x in ("FAIL", "WARN", "판단하지 않음", "PASS") if x in res), "keys": rows}
        a, b = SPAN[inst]
        lv = {k: round(rms(r([on(k)], 1.05), .1, 1.0), 1) for k in range(a, b + 1)}
        m, k = max((abs(lv[k + 1] - lv[k]), k) for k in range(a, b))
        T["BP-07"] = {"result": "PASS" if m <= 4 else "WARN" if m <= 6 else "FAIL", "max_step_db": round(m, 1), "at": [k, k + 1], "rms_db": lv}
        lat = {v: [t10(r([on(k, v)], .35)) for k in keys] for v in (100, 40)}
        m = float(np.median(lat[100] + lat[40]))
        T["BP-08"] = {"result": "A" if m <= 20 else "B" if m <= 50 else "C", "median_ms": m, "t10_ms": lat}
        rows = {}
        for k in keys:
            x = r([e for i in range(4) for e in (on(k, 100, i * 2.0), (i * 2.0 + .5, "off", k, 0))], 8.0)
            s, kinds = [x[int(i * 2 * SR):int((i * 2 + .5) * SR)] for i in range(4)], []
            for y in s:
                if all(corr(y, z) < .98 for z in kinds):
                    kinds.append(y)
            rows[k] = len(kinds)
        T["BP-09"] = {"result": "측정", "waveforms": rows}
    return T


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("patch", type=Path)
    ap.add_argument("--inst", choices=KEYS, required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--program", type=int, default=0)
    ap.add_argument("--open", type=Path)
    ap.add_argument("--open-program", type=int)
    ap.add_argument("--short", action="store_true", help="스타카토 같은 짧은 소리. BP-02·03·05를 해당 없음으로 둔다")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    import hashlib
    r = Src(a.patch, a.program)
    opened = Src(a.open, 0) if a.open else Src(a.patch, a.open_program) if a.open_program is not None else None
    T = tests(r, a.inst, opened, a.short)
    res = {"schema": "ike.brass_probe.v1", "date": "2026-12-25", "name": a.name, "patch": a.patch.name, "program": a.program, "patch_sha256": hashlib.sha256(a.patch.read_bytes()).hexdigest(),
           "script": "docs/ike/tools/ike_brass_probe.py", "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), "render_conditions": f"offline, {SR} Hz, 동시 발음 {POLY}, 렌더마다 새 엔진",
           "engine": {k: r.info[k] for k in ("engine", "engine_version")}, "preset": next((n for k, n in r.info.get("presets", []) if k == a.program), None) if r.kind == "fluidsynth" else None, "tests": T}
    a.out.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)), encoding="utf-8")
    print(a.name, {k: v["result"] for k, v in T.items()})


if __name__ == "__main__":
    main()
