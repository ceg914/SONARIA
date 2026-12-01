#!/usr/bin/env python3
"""SFZ 엔진 호환성 비교(sfizz vs liquidsfz). 결과: artifacts/step0/results/SFZ_COMPAT.json

1) 파서 수준: opcode 하나만 넣은 SFZ를 엔진별로 로드해 '모르는 opcode'로 보고되는지 확인
   (sfizz: getUnknownOpcodes, liquidsfz: 로드 경고 "unsupported opcode"). 값이 아니라 이름 인식 여부만 본다.
2) 동작 수준: 자체 생성 사인 샘플로 기능별 SFZ를 만들고 렌더 결과를 수치로 판정한다.
샘플·SFZ는 모두 자체 생성(외부 저작물 없음).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "prototypes" / "step0" / "python"))
import step0_common as C  # noqa: E402

fc = C.load_engine_module()
SR = 48000
FIX = C.ARTIFACTS / "sfz_fixture"
ENGINES = [e for e in ("sfizz", "liquidsfz") if e in fc.available_backends()]


# ---------------------------------------------------------------- 샘플
def tone(freq, seconds, amp=0.5, harmonics=1, lead_silence=0.0):
    t = np.arange(int(seconds * SR)) / SR
    y = sum(amp / h * np.sin(2 * np.pi * freq * h * t) for h in range(1, harmonics + 1))
    y = y * np.minimum(1, t / 0.002)  # 2 ms 페이드 인(클릭 방지)
    if lead_silence:
        y = np.concatenate([np.zeros(int(lead_silence * SR)), y])
    return y.astype(np.float32)


def make_samples():
    FIX.mkdir(parents=True, exist_ok=True)
    spec = {"a440.wav": tone(440, 2.0), "a440_soft.wav": tone(440, 2.0, 0.2, 1), "a440_bright.wav": tone(440, 2.0, 0.5, 8),
            "e660.wav": tone(660, 2.0), "bb466.wav": tone(466.16, 2.0), "a880.wav": tone(880, 1.0),
            "short440.wav": tone(440, 0.3), "lead_silence440.wav": tone(440, 1.0, lead_silence=0.5)}
    for name, y in spec.items():
        sf.write(str(FIX / name), y, SR, subtype="PCM_24")


def sfz(name, body):
    p = FIX / f"{name}.sfz"
    p.write_text(body, encoding="utf-8")
    return p


# ---------------------------------------------------------------- 렌더 도구
def render(engine, path, events, seconds, offline=True):
    e = fc.Engine(48000.0, 4096, 960)
    try:
        t = e.add_track("x", engine, str(path), 0, 0, 64, offline)
    except Exception as ex:
        e.shutdown()
        return None, {"load_error": str(ex)}
    e.set_events([(tick, t, *rest) for tick, *rest in events])
    e.play()
    x = e.render(int(seconds * SR), 512)
    info = e.tracks()[0]["info"]
    e.shutdown()
    return x, info


def sec(s):
    return int(round(s * 1920))


def f0(x, a, b):
    seg = x[int(a * SR):int(b * SR)].mean(axis=1)
    if len(seg) < 256 or np.abs(seg).max() < 1e-5:
        return None
    return round(C.dominant_freq(np.stack([seg, seg], 1), SR, 50, 5000), 1)


def lvl(x, a, b):
    return round(C.db(C.rms(x[int(a * SR):int(b * SR)])), 1)


def centroid(x, a, b):
    seg = x[int(a * SR):int(b * SR)].mean(axis=1)
    spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg))))
    f = np.fft.rfftfreq(len(seg), 1 / SR)
    return round(float((spec * f).sum() / (spec.sum() + 1e-20)), 1)


# ---------------------------------------------------------------- 1) 파서 수준
PROBE_VALUES = {"loop_mode": "loop_continuous", "trigger": "release", "fil_type": "lpf_2p", "off_mode": "fast",
                "sw_label": "x", "group_label": "x", "region_label": "x", "master_label": "x", "sw_vel": "current",
                "sample": "a440.wav", "direction": "forward", "xf_velcurve": "power", "xf_keycurve": "power",
                "xf_cccurve": "power", "sustain_sw": "on", "sostenuto_sw": "on", "loopmode": "loop_continuous"}


def probe_list():
    names = set()
    liq = Path(str(C.REPO)).parent / "x"  # 자리
    md = Path("/tmp/claude-0/src/liquidsfz/OPCODES.md")
    if md.is_file():
        for line in md.read_text().splitlines():
            m = re.match(r"\*\s+([A-Za-z0-9_]+)", line.strip())
            if m:
                names.add(m.group(1))
    st = C.REPO / "docs" / "step0_5_evidence" / "sfz_opcodes_static.json"
    if st.is_file():
        d = json.loads(st.read_text(encoding="utf-8"))
        for ops in d["feature_table"].values():
            names.update(ops)
        names.update(d["sfizz"])
    out = set()
    for n in names:
        n = n.replace("&", "1").replace("N", "1")
        n = re.sub(r"_N$", "_1", n)
        if re.fullmatch(r"[a-z0-9_]+", n) and n not in ("sample", "default_path"):
            out.add(n)
    return sorted(out)


def parser_probe():
    ops = probe_list()
    res = {}
    for op in ops:
        val = PROBE_VALUES.get(op, "1")
        p = sfz("probe", f"<region> sample=a440.wav lokey=0 hikey=127 {op}={val}\n")
        res[op] = {}
        for eng in ENGINES:
            _, info = render(eng, p, [], 0.01)
            if "load_error" in info:
                res[op][eng] = "load_error"
            else:
                res[op][eng] = "unknown" if op in info["unknown_opcodes"] else "accepted"
    return res


# ---------------------------------------------------------------- 2) 동작 수준
def behaviour():
    T = {}
    hdr = "<control> default_path=./\n"

    def run(name, body, events, seconds, judge, note=""):
        p = sfz(name, hdr + body)
        T[name] = {"note": note}
        for eng in ENGINES:
            x, info = render(eng, p, events, seconds)
            if x is None:
                T[name][eng] = {"ok": False, "error": info["load_error"]}
                continue
            try:
                m = judge(x)
            except Exception as ex:  # 측정 실패도 결과로 남긴다
                m = {"ok": False, "error": f"{type(ex).__name__}: {ex}"}
            m["unknown_opcodes"] = info.get("unknown_opcodes", [])
            T[name][eng] = m

    on = lambda t, k, v=100: (sec(t), "on", 0, k, v)
    off = lambda t, k: (sec(t), "off", 0, k, 0)

    run("velocity_layers", "<region> sample=a440_soft.wav key=69 lovel=1 hivel=63\n<region> sample=a440_bright.wav key=69 lovel=64 hivel=127\n",
        [on(0.1, 69, 30), off(0.5, 69), on(1.0, 69, 120), off(1.4, 69)], 2.0,
        lambda x: (lambda c1, c2: {"centroid_soft": c1, "centroid_loud": c2, "ok": c2 > c1 * 1.5})(centroid(x, 0.15, 0.45), centroid(x, 1.05, 1.35)))
    run("keyswitch_sw_last", "<group> sw_lokey=24 sw_hikey=25 sw_default=24\n<region> sw_last=24 sample=a440.wav key=69\n<region> sw_last=25 sample=e660.wav key=69 pitch_keycenter=69\n",
        [on(0.0, 25), off(0.05, 25), on(0.1, 69), off(0.5, 69), on(0.7, 24), off(0.75, 24), on(0.8, 69), off(1.2, 69)], 1.5,
        lambda x: (lambda a, b: {"f_after_sw25": a, "f_after_sw24": b, "ok": bool(a and b and abs(a - 660) < 10 and abs(b - 440) < 10)})(f0(x, 0.15, 0.45), f0(x, 0.85, 1.15)))
    run("round_robin_seq", "<region> seq_length=2 seq_position=1 sample=a440.wav key=69\n<region> seq_length=2 seq_position=2 sample=bb466.wav key=69 pitch_keycenter=69\n",
        [on(0.1, 69), off(0.4, 69), on(0.6, 69), off(0.9, 69), on(1.1, 69), off(1.4, 69)], 1.6,
        lambda x: (lambda a, b, c: {"f": [a, b, c], "ok": bool(a and b and c and abs(a - c) < 5 and abs(a - b) > 15)})(f0(x, 0.15, 0.35), f0(x, 0.65, 0.85), f0(x, 1.15, 1.35)))
    run("loop_continuous", "<region> sample=short440.wav key=69 loop_mode=loop_continuous loop_start=4800 loop_end=9600\n",
        [on(0.0, 69), off(1.8, 69)], 2.0, lambda x: (lambda l: {"level_at_1_2s_db": l, "ok": l > -40})(lvl(x, 1.1, 1.3)),
        note="0.3초 샘플을 0.1~0.2초 구간 반복. 반복이 없으면 0.3초 뒤 무음")
    run("ampeg_attack_release", "<region> sample=a440.wav key=69 ampeg_attack=0.2 ampeg_release=0.5\n",
        [on(0.0, 69), off(1.0, 69)], 1.8,
        lambda x: (lambda a, b, c: {"level_0_02s": a, "level_0_5s": b, "level_1_2s": c, "ok": a < b - 10 and c > -80 and c < b - 3})(lvl(x, 0.0, 0.04), lvl(x, 0.4, 0.6), lvl(x, 1.15, 1.25)),
        note="0.2초 attack: 시작이 작아야 함, 0.5초 release: note off 0.2초 뒤에도 소리 남음")
    run("amp_veltrack_0", "<region> sample=a440.wav key=69 amp_veltrack=0\n",
        [on(0.1, 69, 20), off(0.5, 69), on(1.0, 69, 127), off(1.4, 69)], 2.0,
        lambda x: (lambda a, b: {"lv_vel20": a, "lv_vel127": b, "ok": abs(a - b) < 1.0})(lvl(x, 0.2, 0.45), lvl(x, 1.1, 1.35)))
    run("cc20_amplitude", "<region> sample=a440.wav key=69 amplitude_oncc20=100\n",
        [(sec(0.0), "cc", 0, 20, 10), on(0.1, 69), (sec(0.5), "cc", 0, 20, 127), off(1.0, 69)], 1.2,
        lambda x: (lambda a, b: {"lv_cc20_10": a, "lv_cc20_127": b, "ok": b > a + 6})(lvl(x, 0.2, 0.45), lvl(x, 0.6, 0.9)),
        note="기본 CC7(볼륨)과 겹치지 않는 CC20. amplitude 기본값(100)")
    run("cc_amplitude", "<region> sample=a440.wav key=69 amplitude_oncc7=100 amplitude=0\n",
        [(sec(0.0), "cc", 0, 7, 10), on(0.1, 69), (sec(0.5), "cc", 0, 7, 127), off(1.0, 69)], 1.2,
        lambda x: (lambda a, b: {"lv_cc7_10": a, "lv_cc7_127": b, "ok": b > a + 6})(lvl(x, 0.2, 0.45), lvl(x, 0.6, 0.9)),
        note="첫 설계(amplitude=0에서 CC7로 올림). 결과 보존용으로 남김. 두 엔진 모두 무음이면 amplitude_oncc를 곱으로 적용한다는 뜻")
    run("bend_up_1200", "<region> sample=a440.wav key=69 bend_up=1200\n",
        [on(0.1, 69), (sec(0.5), "bend", 0, 0, 0, 8191), off(1.0, 69)], 1.2,
        lambda x: (lambda a, b: {"f_before": a, "f_after": b, "ok": bool(a and b and abs(b / a - 2.0) < 0.02)})(f0(x, 0.15, 0.45), f0(x, 0.6, 0.95)))
    run("trigger_release", "<region> sample=a440.wav key=69\n<region> trigger=release sample=a880.wav key=69 pitch_keycenter=69\n",
        [on(0.1, 69), off(0.5, 69)], 1.0,
        lambda x: (lambda a: {"f_after_off": a, "ok": bool(a and abs(a - 880) < 10)})(f0(x, 0.55, 0.85)))
    run("group_off_by_choke", "<region> group=1 off_by=2 sample=a440.wav key=69\n<region> group=2 sample=e660.wav key=71 pitch_keycenter=71\n",
        [on(0.1, 69), on(0.5, 71), off(1.0, 69), off(1.0, 71)], 1.2,
        lambda x: (lambda f: {"f_after_choke": f, "ok": bool(f and abs(f - 660) < 10)})(f0(x, 0.6, 0.9)),
        note="key 71 연주 시 group 1(440 Hz)이 끊겨 660 Hz만 남아야 함")
    run("tune_100", "<region> sample=a440.wav key=69 tune=100\n", [on(0.1, 69), off(0.6, 69)], 0.8,
        lambda x: (lambda f: {"f": f, "ok": bool(f and abs(1200 * np.log2(f / 440) - 100) < 5)})(f0(x, 0.15, 0.55)))
    run("transpose_12", "<region> sample=a440.wav key=69 transpose=12\n", [on(0.1, 69), off(0.6, 69)], 0.8,
        lambda x: (lambda f: {"f": f, "ok": bool(f and abs(f - 880) < 5)})(f0(x, 0.15, 0.55)))
    run("pitch_keytrack_0", "<region> sample=a440.wav lokey=60 hikey=80 pitch_keycenter=69 pitch_keytrack=0\n",
        [on(0.1, 72), off(0.5, 72)], 0.7, lambda x: (lambda f: {"f": f, "ok": bool(f and abs(f - 440) < 5)})(f0(x, 0.15, 0.45)))
    run("offset_24000", "<region> sample=lead_silence440.wav key=69 offset=24000\n", [on(0.1, 69), off(0.5, 69)], 0.7,
        lambda x: (lambda l: {"level_first_0_2s": l, "ok": l > -30})(lvl(x, 0.12, 0.3)), note="0.5초 무음 뒤 소리 샘플, offset으로 무음 건너뜀")
    run("filter_lpf", "<region> sample=a440_bright.wav key=69 fil_type=lpf_2p cutoff=600\n", [on(0.1, 69), off(0.6, 69)], 0.8,
        lambda x: (lambda c: {"centroid": c, "ok": c < 700})(centroid(x, 0.15, 0.55)), note="필터 없음 기준 중심 주파수는 약 1,200 Hz")
    run("xfade_velocity", "<region> sample=a440.wav key=69 xfin_lovel=1 xfin_hivel=127\n",
        [on(0.1, 69, 20), off(0.5, 69), on(1.0, 69, 127), off(1.4, 69)], 2.0,
        lambda x: (lambda a, b: {"lv_vel20": a, "lv_vel127": b, "ok": b > a + 10})(lvl(x, 0.2, 0.45), lvl(x, 1.1, 1.35)))
    run("sustain_pedal_cc64", "<region> sample=a440.wav key=69 ampeg_release=0.05\n",
        [(sec(0.05), "cc", 0, 64, 127), on(0.1, 69), off(0.3, 69), (sec(0.9), "cc", 0, 64, 0)], 1.2,
        lambda x: (lambda a, b: {"lv_pedal_held_0_6s": a, "lv_after_pedal_up_1_1s": b, "ok": a > -30 and b < -60})(lvl(x, 0.5, 0.7), lvl(x, 1.05, 1.15)))
    run("trigger_legato", "<region> sample=a440.wav key=69 trigger=first\n<region> sample=e660.wav key=69 pitch_keycenter=69 trigger=legato\n<region> sample=a440.wav key=60 pitch_keycenter=69\n",
        [on(0.1, 69), off(0.4, 69), on(0.6, 60), on(0.7, 69), off(1.0, 69), off(1.0, 60)], 1.2,
        lambda x: (lambda a, b: {"f_alone": a, "f_while_other_held_contains_660": b, "ok": bool(a and abs(a - 440) < 10 and b)})(f0(x, 0.15, 0.35),
                   (lambda s: bool(np.abs(np.fft.rfft(s.mean(axis=1)))[int(660 * len(s) / SR)] > 0.1 * np.abs(np.fft.rfft(s.mean(axis=1))).max()))(x[int(0.75 * SR):int(0.95 * SR)])))
    run("define_include", "#define $KEY 69\n<region> sample=a440.wav key=$KEY\n", [on(0.1, 69), off(0.5, 69)], 0.7,
        lambda x: (lambda l: {"level": l, "ok": l > -30})(lvl(x, 0.15, 0.45)))
    run("note_offset_control", "<control> note_offset=12\n<region> sample=a440.wav key=81 pitch_keycenter=81\n",
        [on(0.1, 69), off(0.4, 69), on(0.6, 81), off(0.9, 81), on(1.1, 93), off(1.4, 93)], 1.6,
        lambda x: (lambda a, b, c: {"lv_play69": a, "lv_play81": b, "lv_play93": c,
                                    "effect": "들어오는 음 +12" if a > -30 else ("region 키 +12" if c > -30 else ("효과 없음" if b > -30 else "무음")),
                                    "ok": a > -30 or c > -30})(lvl(x, 0.15, 0.35), lvl(x, 0.65, 0.85), lvl(x, 1.15, 1.35)),
        note="첫 설계는 69 연주만 확인해 두 엔진 모두 무음. 방향 해석이 엔진마다 다를 수 있어 69·81·93을 모두 연주해 어느 쪽으로 옮겨졌는지 기록")
    return T


def main():
    make_samples()
    parser = parser_probe()
    beh = behaviour()
    summ = {eng: {"parser_accepted": sum(1 for v in parser.values() if v.get(eng) == "accepted"),
                  "parser_total": len(parser),
                  "behaviour_ok": sorted(k for k, v in beh.items() if v.get(eng, {}).get("ok")),
                  "behaviour_fail": sorted(k for k, v in beh.items() if not v.get(eng, {}).get("ok"))} for eng in ENGINES}
    diff = {op: v for op, v in parser.items() if len(set(v.values())) > 1}
    C.record("SFZ_COMPAT", "PASS", {"engines": ENGINES, "summary": summ, "parser_differences": diff, "parser_probe": parser,
                                    "behaviour": beh, "status_meaning": "측정을 수행하고 기록함(엔진 합격 판정 아님)",
                                    "command": "python tools/sfz_compat.py"})
    for eng, s in summ.items():
        print(eng, "parser", s["parser_accepted"], "/", s["parser_total"], "behaviour ok", len(s["behaviour_ok"]), "fail", s["behaviour_fail"])
    print("parser differences:", len(diff))


if __name__ == "__main__":
    main()
