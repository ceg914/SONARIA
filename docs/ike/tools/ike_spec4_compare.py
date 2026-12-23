#!/usr/bin/env python3
"""정답을 아는 합성 음원을 3판 도구와 4판 도구에 똑같이 넣고 표를 만든다(계획 IKE_P15_PLAN.md 4장).

  python docs/ike/tools/ike_spec4_compare.py --out docs/ike/p15_spec4_synthetic.json
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import hashlib
import importlib.util
import json
import struct
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

IKE = Path(__file__).resolve().parents[1]
BUILD = IKE.parents[1] / "build" / "native"
SR = 48000
NORMAL, ODD = (1, 0.6, 0.35, 0.2), (1, 0.02, 0.33, 0.02, 0.2, 0, 0.14, 0, 0.1)
ODD_WEAK, NO_FUND, SINE = (0.0007, 0, 1, 0, 0.5, 0, 0.3, 0, 0.1), (0.0007, 0.18, 1, 0.5, 0.14, 0.3, 0.07), (1,)


def tools():
    sys.path[:0] = [str(IKE / "tools"), str(BUILD)]
    import ike_patch_probe as v4
    import ike_render_dropout as drop
    drop.run = lambda *a, **k: {"different_renders": 0, "sample_failures": 0}  # 반복 렌더 시험은 이 비교와 관계없다
    spec = importlib.util.spec_from_file_location("v3", IKE / "archive" / "ike_patch_probe_v3.py")
    v3 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(v3)
    return v3, v4


def tone(midi, harm=NORMAL, sec=2.0, level=0.12, decay=0.0, inharm=0.0, noise=0.0, attack=0.003, release=0.0, tail=0.0, fade=0.0, same_decay=False):
    """decay: 기본음이 1초에 줄어드는 dB(배음은 더 빨리. same_decay면 모두 같게). release: 끝나기 전 잦아드는 시간. tail: 그 뒤의 조용한 부분. fade: 맨 끝을 지우는 시간."""
    n = int(sec * SR)
    t = np.arange(n) / SR
    f = 440 * 2 ** ((midi - 69) / 12)
    x = sum(a * np.sin(2 * np.pi * f * k * np.sqrt(1 + inharm * k * k) * t + 0.7 * k) * 10 ** (-decay * (1 if same_decay else k) * t / 20) for k, a in enumerate(harm, 1) if a and f * k < 20000)
    x = x * level * np.minimum(t / attack, 1)
    if release or tail:
        end = sec - tail
        x *= np.where(t < end - release, 1.0, np.where(t < end, 10 ** (-60 * (t - end + release) / max(release, 1e-6) / 20), 1e-3))
    if fade:
        x *= np.clip((sec - t) / fade, 0, 1)
    return x + noise * np.random.default_rng(7).normal(size=n)


def dirty(x, midi, kind):
    """실제 녹음에 있는 것들: 저역 울림, 다른 줄의 공명, 잡음(kind가 숫자면 그 크기). 깨끗한 합성음만으로는 잡지 못한 오류가 있었다."""
    t = np.arange(len(x)) / SR
    if kind == "rumble":
        return x + 0.006 * sum(np.sin(2 * np.pi * f * t + i) for i, f in enumerate((31, 47, 62, 88)))
    if kind == "sympathetic":
        return x + 0.0036 * sum(np.sin(2 * np.pi * 440 * 2 ** ((midi + d - 69) / 12) * t + d) for d in (-12, -7, 5, 16))
    return x + kind * np.random.default_rng(midi).normal(size=len(x))


def write(p: Path, x, loop=False):
    sf.write(p, np.stack([x, x], 1).astype(np.float32), SR, subtype="PCM_24")
    if loop:  # smpl 청크: 처음부터 끝까지 되풀이
        b = bytearray(p.read_bytes())
        c = b"smpl" + struct.pack("<I", 60) + struct.pack("<9I", 0, 0, 0, 60, 0, 0, 0, 1, 0) + struct.pack("<6I", 0, 0, 1000, len(x) - 1, 0, 0)
        b += c
        b[4:8] = struct.pack("<I", len(b) - 8)
        p.write_bytes(bytes(b))


def probe(v, folder: Path, text: str, render=True):
    """3판은 그때의 원인 계산 모듈(보관본)과 함께 돌린다."""
    if v.SPEC == "3":
        spec = importlib.util.spec_from_file_location("ike_cause", IKE / "archive" / "ike_cause_v3.py")
        sys.modules["ike_cause"] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sys.modules["ike_cause"])
    else:
        sys.modules.pop("ike_cause", None)
        import ike_cause  # noqa: F401
    (folder / "p.sfz").write_text(text, encoding="utf-8")
    st = v.static_checks(folder / "p.sfz")
    return st["tests"], (v.render_checks(folder / "p.sfz", st, BUILD) if render else None)


def keyed(folder, items, extra="ampeg_release=0.3"):
    """건반마다 자기 샘플을 가진 패치 하나."""
    for k, x in items.items():
        write(folder / f"k{k}.wav", *(x if isinstance(x, tuple) else (x,)))
    return "".join(f"<region> sample=k{k}.wav key={k} {extra}\n" for k in items)


def row(group, case, truth, a, b):
    return {"group": group, "case": case, "truth": truth, "spec3": a, "spec4": b, "spec3_ok": a == truth, "spec4_ok": b == truth}


def pitch(folder):
    """정답: 건반의 음에서 몇 센트 벗어났는가(±5센트 안이면 같다고 본다)."""
    p = {28: ("보통, 낮은 음", 0, NORMAL, {}), 52: ("보통, 가운데 음", 0, NORMAL, {}), 88: ("보통, 높은 음", 0, NORMAL, {}), 100: ("보통, 아주 높은 음", 0, NORMAL, {}),
         33: ("기본음이 거의 없음(A1)", 0, NO_FUND, {}), 35: ("기본음이 거의 없음(B1)", 0, NO_FUND, {}), 38: ("기본음이 거의 없음(D2)", 0, NO_FUND, {}),
         41: ("정말로 한 옥타브 높은 녹음(낮은 음)", 1200, NORMAL, {}), 60: ("정말로 한 옥타브 높은 녹음", 1200, NORMAL, {}), 62: ("정말로 한 옥타브 낮은 녹음", -1200, NORMAL, {}), 74: ("정말로 한 옥타브 낮은 녹음(높은 음)", -1200, NORMAL, {}),
         55: ("12도 높은 녹음", 1900, NORMAL, {}), 50: ("홀수 배음이 셈, 낮은 음", 0, ODD, {}), 57: ("홀수 배음이 셈", 0, ODD, {}), 82: ("홀수 배음이 셈, 높은 음", 0, ODD, {}),
         64: ("홀수 배음이 센 소리가 정말로 한 옥타브 높음", 1200, ODD, {}), 45: ("홀수 배음만 있고 기본음이 약함", 0, ODD_WEAK, {}), 53: ("홀수 배음만 있고 기본음이 약함", 0, ODD_WEAK, {}),
         69: ("순음", 0, SINE, {}), 30: ("배음이 벌어진 현", 0, NORMAL, {"inharm": 4e-5, "decay": 5}), 43: ("배음이 벌어진 현", 0, NORMAL, {"inharm": 4e-5, "decay": 5}),
         71: ("30센트 높음", 30, NORMAL, {}), 66: ("잡음이 섞임", 0, NORMAL, {"noise": 0.004}),
         47: ("저역 울림이 섞임, 낮은 음", 0, NORMAL, {"dirt": "rumble"}), 84: ("저역 울림이 섞인 순음", 0, SINE, {"dirt": "rumble"}), 59: ("다른 줄의 공명이 섞임", 0, NORMAL, {"dirt": "sympathetic", "decay": 5}),
         79: ("다른 줄의 공명이 섞인 순음", 0, SINE, {"dirt": "sympathetic", "decay": 5}), 93: ("잡음이 큰 높은 음", 0, SINE, {"dirt": 0.02, "decay": 5})}
    items = {k: tone(k + c / 100, h, **{n: v for n, v in kw.items() if n != "dirt"}) for k, (_, c, h, kw) in p.items()}
    items = {k: dirty(x, k, p[k][3]["dirt"]) if "dirt" in p[k][3] else x for k, x in items.items()}
    text = keyed(folder, items)
    v3, v4 = tools()
    got = [probe(v, folder, text)[1]["per_key"]["None"]["cents"] for v in (v3, v4)]
    near = lambda g, k, c: c if g.get(k) is not None and abs(g[k] - c) <= 5 else g.get(k)  # noqa: E731
    return [row("음높이", f"{n} (건반 {k})", c, near(got[0], k, c), near(got[1], k, c)) for k, (n, c, _, _) in sorted(p.items())]


def endings(folder):
    cut = {60: ("끝까지 잦아든 음", False, (tone(60, sec=9, decay=7),)), 61: ("울리다 끊긴 음(-20 dB)", True, (tone(61, sec=2.9, decay=7),)), 62: ("울리다 끊기고 끝 5 ms를 지운 음", True, (tone(62, sec=2.9, decay=7, fade=0.005),)),
           63: ("지속음이 자연스럽게 끝남", False, (tone(63, sec=3, release=0.25, tail=0.3),)), 64: ("지속음이 도중에 끊김", True, (tone(64, sec=3),)), 65: ("지속음이 끊기고 끝 5 ms를 지움", True, (tone(65, sec=3, fade=0.005),)),
           66: ("짧은 음이 자연스럽게 끝남", False, (tone(66, sec=0.5, release=0.15, tail=0.2),)), 67: ("짧은 음이 도중에 끊김", True, (tone(67, sec=0.25),)), 68: ("루프가 있는 샘플(끝이 큼)", False, (tone(68, sec=2), True))}
    text = keyed(folder, {k: v[2] for k, v in cut.items()})
    v3, v4 = tools()
    old = "PF-12" in probe(v3, folder, text, False)[0]
    r = probe(v4, folder, text, False)[0]["PF-12"]
    hit = {k for c in r["cut"].values() for lo, hi in c["keys"] for k in range(lo, hi + 1)}
    return [row("끊긴 녹음", n, t, None if not old else "?", k in hit) for k, (n, t, _) in cut.items()]


LONG = "lokey=57 hikey=64 pitch_keycenter=60 ampeg_release=5"
GOOD, OTHER = (1, 0.6, 0.35, 0.2), (0.4, 1, 0.3, 0.6)


def repeated(case):
    """반복음 묶음 하나. (정답 판정, 이유)를 비교한다."""
    a, b = tone(60, GOOD, 9, decay=7), tone(60, OTHER, 9, decay=7)
    rnd = f"<region> sample=a.wav {LONG} lorand=0 hirand=0.5\n<region> sample=b.wav {LONG} lorand=0.5 hirand=1\n"
    rr = "".join(f"<region> sample={s}.wav seq_length=3 seq_position={i} {LONG}\n" for s, i in (("a", 1), ("b", 3)))
    one = f"<region> sample=a.wav {LONG}\n"
    return {"정상 녹음 하나": (a, b, one, "WARN same_waveform"), "아주 작은 녹음(-70 dBFS)": (a * 10 ** (-52 / 20), b, one, "FAIL too_quiet"), "빈 녹음": (a * 0, b, one, "FAIL missing"),
            "순환 변주의 빈 순번": (a, b, rr, "FAIL missing"), "무작위 변주 둘 다 정상": (a, b, rnd, "PASS None"), "무작위 변주 하나가 비어 있음": (a, b * 0, rnd, "FAIL missing"),
            "무작위 변주 둘의 크기가 다름(12 dB)": (a, b * 0.25, rnd, "WARN uneven"), "변주라고 적혔지만 파형이 같음": (a, a, rnd, "WARN same_waveform")}[case]


def repetition(folder, case):
    a, b, text, truth = repeated(case)
    write(folder / "a.wav", a)
    write(folder / "b.wav", b)
    out = []
    for v in tools():
        try:
            r = probe(v, folder, text)[1]["tests"]["PE-08"]["by_keyswitch"]["None"]
            out.append(f"{r['result']} {r['reason']}")
        except Exception as ex:  # 3판이 멈추는 경우도 결과다
            out.append(f"도구가 멈춤: {type(ex).__name__}")
    return [row("무음·작은 음·긴 여운의 변주", case, truth, *out)]


def decay(folder):
    items = {k: tone(k, SINE, sec, decay=7) for k, sec in {60: 10, 61: 10, 62: 10, 63: 3, 64: 3, 65: 3, 66: 3}.items()}
    text = keyed(folder, items)
    v3, v4 = tools()
    a, b = (probe(v, folder, text)[1]["tests"]["PE-07"]["by_keyswitch"]["None"]["decay_ms_by_key"] for v in (v3, v4))
    rows = []
    for k, n, t in (("60", "녹음 안에서 40 dB 줄어듦", "5.7초에 -40 dB"), ("63", "3초에 녹음이 끝남(그때 -21 dB)", "감쇠 시간 아님(녹음 끝)")):
        say = lambda r, k=k: "감쇠 시간 아님(녹음 끝)" if "-40" in r[k].get("recording_end", []) else f"{r[k]['-40'] / 1000:.1f}초에 -40 dB"  # noqa: E731
        rows.append(row("감쇠", n, t, say(a), say(b)))
        rows.append(row("감쇠", n + ": 감쇠 속도", "7 dB/s", None, "7 dB/s" if abs((b[k]["db_per_s"] or 0) - 7) < 0.2 else b[k]["db_per_s"]))
    return rows


LOOPS = {"one_shot, 루프 없음": ("loop_mode=one_shot", False, "루프 없음 / PASS"), "루프 표시가 든 WAV에 no_loop": ("loop_mode=no_loop", True, "루프 없음 / PASS"),
         "루프 표시가 든 WAV": ("", True, "루프 있음 / PASS"), "loop_continuous": ("loop_mode=loop_continuous loop_start=4800 loop_end=90000", False, "루프 있음 / PASS")}


def looping(folder, case):
    """누르고 있는 동안 되풀이되는 샘플인가, 그에 맞는 방법으로 지속음을 쟀는가."""
    extra, chunk, truth = LOOPS[case]
    text = keyed(folder, {k: (tone(k, sec=2), chunk) for k in range(60, 68)}, f"ampeg_release=0.3 {extra}")
    got = []
    for v in tools():
        r = probe(v, folder, text)[1]["tests"]["PE-07"]
        got.append(f"루프 {'있음' if r['looped'] else '없음'} / {r['result']}")
    return [row("루프", case, truth, *got)]


JOBS = {"pitch": (pitch,), "endings": (endings,), "decay": (decay,), **{f"loop{i}": (looping, c) for i, c in enumerate(LOOPS)}, **{f"rep{i}": (repetition, c) for i, c in enumerate(
    ("정상 녹음 하나", "아주 작은 녹음(-70 dBFS)", "빈 녹음", "순환 변주의 빈 순번", "무작위 변주 둘 다 정상", "무작위 변주 하나가 비어 있음", "무작위 변주 둘의 크기가 다름(12 dB)", "변주라고 적혔지만 파형이 같음"))}}


def job(name):
    f, *args = JOBS[name]
    with tempfile.TemporaryDirectory() as d:
        return f(Path(d), *args)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path)
    ap.add_argument("--only", nargs="*", default=list(JOBS))
    a = ap.parse_args()
    with cf.ProcessPoolExecutor(4) as ex:
        rows = [r for rs in ex.map(job, a.only) for r in rs]
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()  # noqa: E731
    out = {"schema": "ike.spec_compare.v1", "note": "정답을 아는 합성 음원. 표본과 정답은 스크립트 안에 있다", "spec3_tool_sha256": sha(IKE / "archive" / "ike_patch_probe_v3.py"), "spec4_tool_sha256": sha(IKE / "tools" / "ike_patch_probe.py"),
           "cases": len(rows), "spec3_correct": sum(r["spec3_ok"] for r in rows), "spec4_correct": sum(r["spec4_ok"] for r in rows), "regressions": [r["case"] for r in rows if r["spec3_ok"] and not r["spec4_ok"]], "rows": rows}
    if a.out:
        a.out.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=lambda o: o.item()), encoding="utf-8")
    for r in rows:
        print("O" if r["spec4_ok"] else "X", r["group"], "|", r["case"], "| 정답", r["truth"], "| 3판", r["spec3"], "| 4판", r["spec4"])
    print(out["cases"], out["spec3_correct"], out["spec4_correct"], out["regressions"])
    return 0 if out["spec4_correct"] == out["cases"] else 1


if __name__ == "__main__":
    sys.exit(main())
