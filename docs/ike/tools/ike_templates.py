#!/usr/bin/env python3
"""음원 측정 결과(patch_results.json)에서 패치·엔진 주장을 틀로 찍어 낸다. 모델이 숫자나 범위를 옮겨 적지 않는다.

  python docs/ike/tools/ike_templates.py 결과.json --measured-in docs/ike/x/patch_results.json --prefix CLB --source SRC-X --out 주장.json

- 문장마다 어느 건반을 어떤 조건으로 쟀는지 들어 있다. 재지 않은 건반에 대해서는 말하지 않는다.
- 틀은 한 번만 검토한다. 틀의 해시가 같고 측정 파일이 같으면 문장을 다시 읽지 않는다(review.state = script_read).
- 판정(PASS·FAIL)은 옮기기만 한다. 좋은 소리인지, 쓸 만한지는 말하지 않는다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

DECAY = ("-20", "-40", "-60")
# 문장에 그대로 쓰는 시험 조건과 문턱(명세 4판). 문장 속의 다른 숫자는 모두 측정 파일에서 온다
CONSTANTS = {0.1, 0.2, 0.3, 0.8, 1, 2, 3, 6, 8, 10, 18, 20, 30, 40, 50, 51, 60, 64, 100, 125, 127, 500, 0.5}
RESULT = {"PASS": "합격", "FAIL": "불합격", "WARN": "경고", "측정": "판정 없이 기록", "BLOCKED": "못 잼", "N/A": "해당 없음"}


def num(x) -> str:
    return f"{x:g}"


def spans(keys) -> list[list[int]]:
    out = []
    for k in sorted({int(k) for k in keys}):
        if out and out[-1][1] == k - 1:
            out[-1][1] = k
        else:
            out.append([k, k])
    return out


def key_text(sp) -> str:
    return ", ".join(f"{a}번" if a == b else f"{a}~{b}번" for a, b in sp)


def rng(vals, unit="") -> str:
    lo, hi = min(vals), max(vals)
    return f"{num(lo)}{unit}" if lo == hi else f"{num(lo)}~{num(hi)}{unit}"


def listed(keys) -> str:
    return "·".join(str(k) for k in keys) + "번"


class Patch:
    def __init__(self, m: dict):
        self.m, self.f, self.r, self.arts = m, m["file_checks"], m.get("render_checks", {}), m["articulations"]
        self.label = {str(a["keyswitch"]): a["label"] for a in self.arts}

    def each(self, test: str, say) -> str:
        """키스위치마다 한 마디씩. 키스위치가 없으면 이름을 붙이지 않는다."""
        rows = self.r[test]["by_keyswitch"]
        parts = [(self.label.get(ks), say(ks, r)) for ks, r in rows.items()]
        return " ".join(t if lab is None else f"{lab}: {t}" for lab, t in parts)

    def on(self, test: str, ks: str) -> str:
        """그 키스위치에서 소리 나는 건반(PE-01) 또는 시험이 고른 세 건반(다른 시험)."""
        r = self.r[test]["by_keyswitch"][ks]
        return key_text(r["sounding"]) if test == "PE-01" else listed(r["keys"])

    # ---------------------------------------------------------------- 파일
    def key_range(self):
        u = self.f["PF-02"]["union"]
        v = {"union": [u[0][0], u[-1][1]]}
        s = f"이 패치의 영역은 {key_text(u)} 건반을 덮는다." + ("" if len(u) == 1 else " 그 사이에 빈 건반이 있다.")
        if len(self.arts) > 1:
            v["per_keyswitch"] = {a["label"]: [a["key_spans"][0][0], a["key_spans"][-1][1]] for a in self.arts}
            s += " 키스위치별로는 " + ", ".join(f"{a['label']} {key_text(a['key_spans'])}" for a in self.arts) + "이다."
        return "PF-02", s, v, "present"

    def keyswitch_zone(self):
        z = self.f["PF-03"]["keyswitch_zone"]
        if not z:
            return None
        u = self.f["PF-02"]["union"]
        return "PF-03", f"키스위치 건반은 {key_text(z)}이고 연주 건반({key_text(u)})과 {'겹치지 않는다' if self.f['PF-03']['result'] == 'PASS' else '겹친다'}.", {"keyswitch_midi": [z[0][0], z[-1][1]], "playing_midi": [u[0][0], u[-1][1]]}, "present"

    def articulations(self):
        if len(self.arts) < 2:
            return None
        return "PF-03", f"키스위치로 고르는 소리는 {len(self.arts)}가지이고 파일에 적힌 이름은 " + ", ".join(a["label"] or "(이름 없음)" for a in self.arts) + "이다.", {str(a["keyswitch"]): a["label"] for a in self.arts}, "present"

    def velocity_layers(self):
        def one(a):
            return ", ".join(f"{key_text(x['key_spans'])} {len(x['layers'])}단({', '.join(f'{lo}~{hi}' for lo, hi in x['layers'])})" for x in a["velocity_layers"])
        s = "건반마다의 속도층(괄호는 velocity 구간). " + " ".join((f"{a['label']}: " if a["label"] else "") + one(a) + "." for a in self.arts)
        return "PF-04", s, {"layers": [{"keys": x["key_spans"], "layers": x["layers"]} for a in self.arts for x in a["velocity_layers"]]}, None

    def variation(self):
        rnd, rr = [a for a in self.arts if a["random_ranges"]], [a for a in self.arts if a["round_robin"]]
        names = lambda xs: ", ".join(a["label"] or "모든 건반" for a in xs)  # noqa: E731
        s = "같은 음을 되풀이할 때 바꿔 쓰는 녹음(무작위 변주, 라운드로빈)이 없다." if not rnd and not rr else \
            "같은 음을 되풀이할 때 바꿔 쓰는 녹음이 있다: " + "; ".join(([f"무작위 변주 {names(rnd)}"] if rnd else []) + ([f"라운드로빈 {names(rr)}"] if rr else [])) + ". 나머지 키스위치에는 없다." * (len({*map(id, rnd), *map(id, rr)}) < len(self.arts))
        if s.endswith(")") or s[-1] not in ".다":
            s += "."
        return "PF-05", s, {"variation": bool(rnd or rr)}, "present" if rnd or rr else "absent"

    def sustain_loop(self):
        n = self.f["PF-06"]
        loops = bool(n["loop_opcodes"] or n["wav_with_smpl_loop"])
        return "PF-06", "샘플에 루프가 있어 누르고 있는 동안 이어진다." if loops else "샘플에 루프가 없다(SFZ 규정과 WAV의 루프 표시 둘 다). 누르고 있어도 녹음 길이를 넘지 못한다.", {"loops": loops}, "present" if loops else "absent"

    def sample_map(self):
        roots = sorted({r for a in self.arts for r in a.get("sample_roots", [])})
        if not roots:
            return None
        far = max(a["max_shift_semitones"] for a in self.arts)
        return "PF-11", f"녹음한 음은 {len(roots)}개({listed(roots)})이고, 나머지 건반은 가까운 녹음을 가장 많게는 {far}반음 옮겨서 낸다.", {"sample_roots": roots, "max_shift_semitones": far, "recorded_notes": len(roots)}, None

    def techniques_named(self):
        found = sorted(k for k, x in self.f["PF-08"]["techniques_named"].items() if x)
        s = "라벨과 샘플 이름에서 찾은 연주법 이름은 " + ", ".join(found) + "뿐이다." if found else "라벨과 샘플 이름에 연주법을 나타내는 말이 없다."
        return "PF-08", s + " 이름이 없는 연주법은 '없음'이 아니라 '미확인'이다.", {"techniques_named": found}, "present" if found else "unknown"

    def recording_end(self):
        t = self.f.get("PF-12")
        if not t or t["result"] == "N/A":
            return None
        cut = {k: v for k, v in sorted(t["cut"].items(), key=lambda x: x[1]["keys"])}
        if not cut:
            s = f"모든 녹음은 마지막 50 ms가 가장 큰 구간보다 40 dB 넘게 작아진 뒤 끝난다(가장 큰 것이 {num(t['end_db_range'][1])} dB)."
        else:
            s = f"소리가 남은 채 끝나는 녹음이 {len(cut)}개 있다: " + ", ".join(f"{key_text(v['keys'])}의 {k.split('/')[-1]}({num(v['end_db'])} dB)" for k, v in cut.items()) + ". 마지막 50 ms와 가장 큰 구간의 차이가 40 dB에 못 미친다는 뜻이고, 귀에 끊겨 들리는지는 듣지 않았다."
        return "PF-12", s, {"cut_keys": spans(k for v in cut.values() for lo, hi in v["keys"] for k in range(lo, hi + 1)), "cut_recordings": len(cut), "end_db": {k.split("/")[-1]: v["end_db"] for k, v in cut.items()}}, "partial" if cut else "present"

    # ---------------------------------------------------------------- 렌더
    def sounding_keys(self):
        def say(ks, r):
            lost = r["should_sound_but_silent"]
            t = f"{key_text(r['sounding'])}에서 소리가 난다."
            if lost:
                quiet, none = r.get("too_quiet"), r.get("no_sound")
                t += f" 영역이 있는데 소리가 모자란 건반은 {key_text(spans(lost))}이다" + (f"(전혀 안 남 {key_text(spans(none)) if none else '없음'}, 너무 작음 {key_text(spans(quiet)) if quiet else '없음'})." if quiet is not None else ".")
            if r["should_be_silent_but_sounds"]:
                t += f" 영역이 없는데 소리 나는 건반은 {key_text(spans(r['should_be_silent_but_sounds']))}이다."
            return t
        return "PE-01", "키스위치 건반을 뺀 모든 건반을 velocity 100으로 쳤다. " + self.each("PE-01", say), {"by_keyswitch": {ks: r["sounding"] for ks, r in self.r["PE-01"]["by_keyswitch"].items()}}, None

    def pitch(self):
        def off(d):
            """이어진 건반을 묶어 '28~32번 22.3~52.1센트 낮음'."""
            out = []
            for sign, word in ((-1, "낮음"), (1, "높음")):
                ks = [int(k) for k, c in d.items() if c * sign > 0]
                out += [(lo, f"{key_text([[lo, hi]])} {rng([abs(d[str(k)]) for k in range(lo, hi + 1)])}센트 {word}") for lo, hi in spans(ks)]
            return ", ".join(t for _, t in sorted(out))

        def say(ks, r):
            t = f"소리 나는 건반({key_text(self.r['PE-01']['by_keyswitch'][ks]['sounding'])}) 가운데 {r['keys_judged']}개를 판정했고 중앙값은 {num(r['median_cents'])}센트, 가장 큰 오차는 {num(r['worst_abs_cents'])}센트다({RESULT[r['result']]})." if r["keys_judged"] else "소리가 짧아 판정하지 않았다."
            if r["over_20"]:
                t += f" 20센트를 넘은 건반: {off(r['over_20'])}."
            if r["short_note_keys"] and r["keys_judged"]:
                t += f" 소리가 0.2초에 못 미쳐 판정하지 않은 건반은 {r['short_note_keys']}개다({key_text(r['short_keys'])}, 가장 큰 측정값 {num(r['short_worst_abs_cents'])}센트)."
            elif r["short_note_keys"]:
                t += f" 측정값만 적으면 가장 큰 오차가 {num(r['short_worst_abs_cents'])}센트다({key_text(r['short_keys'])}, 건반 {r['short_note_keys']}개)."
            if r.get("methods_disagree"):
                t += f" {key_text(spans(r['methods_disagree']))}은 두 가지 방법이 서로 다른 음으로 읽었다. 기본음이 약해 옥타브가 애매하게 들릴 수 있다."
            return t
        return "PE-02", "평균율(A4=440)과 비교한 음높이, velocity 100. " + self.each("PE-02", say), {"by_keyswitch": {ks: {k: r[k] for k in ("result", "keys_judged", "median_cents", "worst_abs_cents", "over_20", "short_note_keys", "short_worst_abs_cents")} | {"methods_disagree": spans(r.get("methods_disagree") or [])} for ks, r in self.r["PE-02"]["by_keyswitch"].items()}}, None

    def keyswitch(self):
        t = self.r["PE-03"]
        if t["result"] == "N/A":
            return None
        same = t["same_sound_pairs"]
        s = f"{t['key']}번 건반에서 키스위치마다 " + ("서로 다른 녹음을 고르고 파형도 다르다." if not same else f"같은 소리가 나는 짝이 있다({', '.join(same)}).") + f" 키스위치만 눌렀을 때의 피크는 가장 큰 것이 {num(max(t['keyswitch_alone_peak_dbfs'].values()))} dBFS다. 한 번 누른 뒤 이어서 친 10음에서 그 소리가 유지된 횟수는 " + ", ".join(f"{self.label[ks]} {n}" for ks, n in t["persist_of_10"].items()) + "이다."
        return "PE-03", s, {"key": t["key"], "same_sound_pairs": same, "persist_of_10": t["persist_of_10"], "keyswitch_alone_peak_dbfs": t["keyswitch_alone_peak_dbfs"]}, None

    def velocity(self):
        def say(ks, r):
            ks_ = r["keys"]
            bad = {k: x["worst_drop_db"] for k, x in ks_.items() if x["worst_drop_db"] > 1}
            t = f"잰 건반 {listed(ks_)}에서 " + ("세게 칠 때 1 dB 넘게 작아진 곳이 없다." if not bad else f"{', '.join(f'{k}번({num(v)} dB)' for k, v in bad.items())}은 더 세게 쳤는데 1 dB 넘게 작아지는 곳이 있다(괄호는 가장 큰 감소).")
            t += f" 가장 여리게 친 것과 가장 세게 친 것의 차는 {rng([x['range_db'] for x in ks_.values()], ' dB')}다."
            big = {k: {v: d for v, d in x["layer_step_db"].items() if abs(d) > 6} for k, x in ks_.items()}
            if any(big.values()):
                t += " 속도층이 바뀌는 자리에서 6 dB 넘게 뛰는 곳: " + ", ".join(f"{k}번 velocity {v}({num(d)} dB)" for k, x in big.items() for v, d in x.items()) + "."
            return t
        return "PE-04", "velocity 8~127을 18단계로 쳤다. " + self.each("PE-04", say), {"by_keyswitch": {ks: {"result": r["result"], "keys": {k: {"worst_drop_db": x["worst_drop_db"], "range_db": x["range_db"]} for k, x in r["keys"].items()}} for ks, r in self.r["PE-04"]["by_keyswitch"].items()}}, None

    def onset_latency(self):
        say = lambda ks, r: f"소리 나는 모든 건반({self.on('PE-01', ks)})의 중앙값은 velocity 100에서 {num(r['median_t10_ms_vel100'])} ms, 40에서 {num(r['median_t10_ms_vel40'])} ms이고, velocity 100에서 건반에 따라 {rng(r['range_ms_vel100'])} ms다." if "grade" in r else "소리 나는 건반이 모자라 재지 못했다."  # noqa: E731
        return "PE-05", "음을 시작한 뒤 처음 0.3초 안의 최대 크기의 10%에 이르기까지 걸리는 시간. " + self.each("PE-05", say), {"by_keyswitch": {ks: {k: r.get(k) for k in ("grade", "median_t10_ms_vel100", "median_t10_ms_vel40", "range_ms_vel100")} for ks, r in self.r["PE-05"]["by_keyswitch"].items()}}, None

    def envelope(self):
        def say(ks, r):
            ks_ = {k: x for k, x in r["keys"].items() if not x.get("silent")}
            if not ks_:
                return "소리가 작아 재지 못했다."
            eff = {k: x["release_effect_at_1s_db"] for k, x in ks_.items()}
            some = {k: v for k, v in eff.items() if v is not None}
            t = f"잰 건반 {listed(ks_)}. 뗀 지 1초 뒤의 크기를 계속 누른 경우와 비교하면 " + (", ".join(f"{k}번 {num(v)} dB" for k, v in some.items()) + "다." if some else "견줄 소리가 남아 있지 않다.")
            if some and len(some) < len(eff):
                t += f" {listed(k for k in eff if k not in some)}은 그때 소리가 남아 있지 않아 견주지 못했다."
            return t + f" 떼고 나서 60 dB 작아지기까지 {rng([x['release_to_-60db_ms'] for x in ks_.values() if x['release_to_-60db_ms'] is not None])} ms 걸린다."
        return "PE-06", "건반을 0.8초 누르고 뗐다. " + self.each("PE-06", say), {"by_keyswitch": {ks: {k: {"release_effect_at_1s_db": x.get("release_effect_at_1s_db"), "release_to_-60db_ms": x.get("release_to_-60db_ms")} for k, x in r["keys"].items()} for ks, r in self.r["PE-06"]["by_keyswitch"].items()}}, None

    def max_sustain(self):
        t7 = self.r["PE-07"]
        if t7["looped"]:
            say = lambda ks, r: f"잰 건반 {listed(r['keys'])}에서 25~30초와 2~5초의 크기 차는 {rng([x['late_minus_early_db'] for x in r['keys'].values()], ' dB')}다."  # noqa: E731
        else:
            def say(ks, r):
                t = f"건반 {listed(r['keys'])}의 소리는 {', '.join(num(x['last_sound_s']) + '초' for x in r['keys'].values())}에 끝난다(피크보다 60 dB 작아진 때). 원본 녹음을 같은 방법으로 잰 시각과 {'맞는다' if all(x['ok'] for x in r['keys'].values()) else '어긋나는 건반이 있다'}."
                d = r.get("decay_ms_by_key", {})
                if any("recording_end" in x for x in d.values()):
                    ended = [k for k, x in d.items() if "-40" in x["recording_end"]]
                    real = {k: x["-40"] / 1000 for k, x in d.items() if k not in ended and x["-40"]}
                    t += f" 세 건반마다 하나씩 잰 {len(d)}개 가운데 "
                    t += f"{listed(ended)}은 40 dB 줄기 전에 녹음이 끝나 감쇠 시간을 말할 수 없다." if ended else "40 dB 줄기 전에 녹음이 끝난 건반은 없다."
                    if real:
                        t += f" 나머지 {len(real)}개에서 40 dB 작아지기까지 {num(round(min(real.values()), 1))}~{num(round(max(real.values()), 1))}초 걸린다."
                return t
        return "PE-07", "velocity 100으로 30초 동안 눌렀다. " + self.each("PE-07", say), {"looped": t7["looped"], "by_keyswitch": {ks: {"result": r["result"], "last_sound_s": {k: x.get("last_sound_s") for k, x in r["keys"].items()}, "ended_by_recording": [int(k) for k, x in r.get("decay_ms_by_key", {}).items() if "-40" in x.get("recording_end", [])]} for ks, r in t7["by_keyswitch"].items()}}, None

    def repetition(self):
        why = {"missing": "빠진 음이 있다", "too_quiet": "빠진 음은 없지만 녹음이 작아 문턱(RMS -60 dBFS)에 못 미치는 건반이 있다", "weakened": "어떤 때는 나고 어떤 때는 문턱(RMS -60 dBFS)에 못 미친다", "not_sounding": "문턱(RMS -60 dBFS)에 못 미치는 음이 있다",
               "uneven": "음은 모두 나지만 크기가 3 dB 넘게 다르다", "same_waveform": "음은 모두 나지만 매번 같은 파형이다", None: "음이 모두 나고 파형도 바뀐다"}

        def say(ks, r):
            ks_, held = r["min_repeat_ms"], r["class"] == "sustain"
            low = [n.replace("@", "번 ").replace("ms", " ms") for n, x in r["notes"].items() if x["sounded"] < x.get("of", 8)]
            judged, other = [x for x in low if not held or " 500 " in x], [x for x in low if held and " 500 " not in x]
            t = f"잰 건반 {listed(ks_)}. " + ("500 ms 간격으로 판정하면 " if held else "두 간격 모두로 판정하면 ") + f"{why[r['reason']]}({RESULT[r['result']]})."
            if judged:
                t += f" 문턱에 못 미친 음이 있는 경우: {', '.join(judged)}."
            if other:
                t += f" 판정에 넣지 않은 125 ms 간격에서는 {', '.join(x.replace(' 125 ms', '') for x in other)}이 문턱에 못 미친다."
            return t + f" 서로 다른 파형의 수는 {', '.join(f'{k}번 {n}개' for k, n in r['distinct_waveforms'].items())}다."
        return "PE-08", "같은 음을 125 ms와 500 ms 간격으로 8번씩 쳤다. " + self.each("PE-08", say), {"by_keyswitch": {ks: {k: r[k] for k in ("result", "reason", "distinct_waveforms", "min_repeat_ms")} for ks, r in self.r["PE-08"]["by_keyswitch"].items()}}, None

    def level_uniformity(self):
        def say(ks, r):
            if "worst_adjacent_db" not in r:
                return "소리 나는 건반이 모자라 재지 못했다."
            o = sorted(r["over_4db"].items(), key=lambda x: -x[1])
            t = f"{self.on('PE-01', ks)}에서 이웃한 건반의 차는 가장 큰 곳이 {num(r['worst_adjacent_db'])} dB이고({RESULT[r['result']]}) 전체 폭은 {num(r['total_spread_db'])} dB다."
            return t + (f" 4 dB를 넘는 자리는 {len(o)}곳이다: " + ", ".join(f"{k}({num(v)} dB)" for k, v in o[:5]) + (" 등" if len(o) > 5 else "") + "." if o else "")
        return "PE-09", "소리 나는 모든 건반을 velocity 100으로 쳐서 0.1~1초의 크기를 쟀다. " + self.each("PE-09", say), {"by_keyswitch": {ks: {k: r.get(k) for k in ("result", "worst_adjacent_db", "over_4db", "total_spread_db")} for ks, r in self.r["PE-09"]["by_keyswitch"].items()}}, None

    def render_quality(self):
        t = self.r["PE-10"]
        ks = sorted({int(k) for r in t["by_keyswitch"].values() for k in r["keys"]})
        peak = max(x["peak_dbfs"] for r in t["by_keyswitch"].values() for x in r["keys"].values())
        rnd = [self.label[ks] or "모든 소리" for ks, r in t["by_keyswitch"].items() if r.get("random_exception")]
        f = t["fresh_engine_repeat"]
        s = f"velocity 127로 친 건반 {listed(ks)}에서 가장 큰 피크는 {num(peak)} dBFS다. 같은 조건으로 두 번 렌더한 것" + (f"(변주가 있는 {', '.join(rnd)}은 비교에서 뺌)" if rnd else "") + f"과 건반 {listed(f['keys'])}을 새 엔진에서 부하 없이 {f['idle']['renders']}번, CPU 부하를 주고 {f['loaded']['renders']}번 렌더한 것에서 "
        s += (f"달라진 것이 없다({RESULT[t['result']]})." if t["result"] == "PASS" else f"달라지거나 기준을 벗어난 것이 있다({RESULT[t['result']]}, 달라진 반복 렌더 {f['different_renders']}개).")
        return "PE-10", s, {"peak_dbfs_max": peak}, None

    def cleanup(self):
        t = self.r["PE-11"]
        return "PE-11", f"건반 {listed(next(iter(self.r['PE-04']['by_keyswitch'].values()))['keys'])}을 1초 누르고 뗀 뒤 {num(t['waited_s'])}초가 지나면 " + ("남은 소리가 없다." if t["result"] == "PASS" else f"소리가 남아 있다(피크 {num(t['tail_peak_dbfs'])} dBFS)."), {"waited_s": t["waited_s"], "tail_peak_dbfs": t["tail_peak_dbfs"]}, None

    def polyphony(self):
        t = self.r["PE-13"]
        if t["result"] == "N/A":
            return None

        def say(ks, r):
            if r["result"] == "N/A":
                return "변주가 있어 판정하지 못했다."
            c, d = r["chords"], r["three_passes"]
            wide = c["wide8"]["keys"]
            s = f"네 음 화음 세 개({', '.join(listed(c[k]['keys']) for k in ('low', 'mid', 'high'))})와 여덟 음 화음({listed(wide)}), 건반 {r['all_keys_held']['notes']}개를 51 ms 간격으로 차례로 눌러 계속 잡기, 같은 간격으로 세 번 훑기({d['notes']}음)를 따로 렌더해 더한 것과 비교했다. "
            s += {"PASS": "빠진 음이 없다.", "FAIL": "빠지거나 바뀐 음이 있다."}.get(r["result"], "화음과 이어 누르기에서는 빠진 음이 없고, " + ("훑기에서 동시 발음 한도에 걸렸다." if r["reason"] == "voice_limit" else "화음의 피크가 0 dBFS를 넘었다."))
            return s + f" 훑기에 필요한 발음 수는 {d['voices']}개다."
        return "PE-13", "이것은 음원이 여러 음을 함께 낼 수 있는지이고, 실제 악기가 낼 수 있는지가 아니다. " + self.each("PE-13", say), {"by_keyswitch": {ks: {"result": r["result"]} | ({"sweep_voices": r["three_passes"]["voices"], "sweep_notes": r["three_passes"]["notes"]} if "three_passes" in r else {}) for ks, r in t["by_keyswitch"].items()}}, None

    def engine_difference(self):
        t = self.r["PE-12"]
        if t["result"] == "BLOCKED":
            return None
        rest = [r["rest_db"] for r in t["by_keyswitch"].values() if "rest_db" in r]
        s = ("소리 나는 건반은 sfizz와 liquidsfz가 같다(velocity 100, 모든 건반)." if not t["sounding_mismatch"] else "sfizz와 liquidsfz에서 소리 나는 건반이 다르다.") + f" liquidsfz가 늘 {num(t['engine_offset_db'])} dB 크게 난다(합성 사인파로 잰 고정 차이)."
        if rest:
            keys = sorted({int(k) for ks in t["by_keyswitch"] for k in self.r["PE-04"]["by_keyswitch"][ks]["keys"]})
            s += f" 그것을 빼면 키스위치마다 건반 세 개({listed(keys)} 가운데), velocity 30과 100에서 남는 차이는 {num(min(a for a, _ in rest))}~{num(max(b for _, b in rest))} dB다."
        return "PE-12", s, {"engine_offset_db": t["engine_offset_db"], "sounding_mismatch": t["sounding_mismatch"]}, None


FILE = ("key_range", "keyswitch_zone", "articulations", "velocity_layers", "variation", "sample_map", "sustain_loop", "techniques_named", "recording_end")
RENDER = ("sounding_keys", "pitch", "keyswitch", "velocity", "onset_latency", "envelope", "max_sustain", "repetition", "level_uniformity", "render_quality", "cleanup", "polyphony", "engine_difference")


def capability(result: str) -> str:
    return {"PASS": "present", "FAIL": "partial"}.get(result, "partial")


def one(m: dict, field: str):
    """(시험, 문장, 값, 능력). 이 음원에 해당하지 않으면 None. 검사 도구가 같은 함수로 다시 찍어 본다."""
    name = field.split(".", 1)[-1]
    if name not in (*FILE, *(RENDER if m.get("render_checks") else ())):
        return None
    got = getattr(Patch(m), name)()
    if got is None or got[0].startswith("PF"):
        return got
    res = m["render_checks"][got[0]]["result"]
    return got[0], got[1], {"result": res, **got[2]}, capability(res)


def claims(m: dict, *, prefix: str, source: str, measured_in: str, scope: str, date: str, by: str) -> list[dict]:
    out, n = [], {"P": 0, "E": 0}
    for name in (*FILE, *RENDER):
        got = one(m, name)
        if got is None:
            continue
        test, statement, value, cap = got
        layer, letter = ("patch", "P") if test.startswith("PF") else ("engine", "E")
        n[letter] += 1
        out.append({"id": f"{prefix}-{letter}-{n[letter]:03d}", "layer": layer, "profile_field": f"{layer}.{name}", "tier": "M", "claim_type": "fact", "statement": statement, "scope": scope, "basis": "direct", "premises": [],
                    "evidence": [{"source_id": source, "locator": test, "read": "full", "supports": "yes", "method": f"음원 명세 {m['patch_spec_version']}판 {test}", "script": m["script"], "measured_in": measured_in}],
                    "conflicts": [], "verdict": "approved", "approved_value": value, "conditions": [], "wording_rev": 1, "review": {"state": "script_read", "wording_rev": 1, "verdict": "agree", "ref": "docs/ike/tools/ike_templates.py"},
                    "history": [{"date": date, "type": "created", "from": None, "to": "approved", "reason": "측정 결과에서 틀로 찍어 냄", "by": by, "criteria_version": "v3", "cause": "none"}], **({"capability": cap} if cap else {}), **({"engine": {**{k: m["engines"]["sfizz"][k] for k in ("name", "version")}, "conditions": m["render_conditions"]}} if layer == "engine" else {})})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("results", type=Path)
    ap.add_argument("--measured-in", required=True)
    ap.add_argument("--prefix", required=True)
    ap.add_argument("--source", required=True)
    ap.add_argument("--scope", required=True)
    ap.add_argument("--date", required=True)
    ap.add_argument("--by", default="ike_templates.py")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    cs = claims(json.loads(a.results.read_text(encoding="utf-8")), prefix=a.prefix, source=a.source, measured_in=a.measured_in, scope=a.scope, date=a.date, by=a.by)
    if a.out:
        a.out.write_text(json.dumps({"schema": "ike.template_claims.v1", "template_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), "claims": cs}, ensure_ascii=False, indent=1), encoding="utf-8")
    for c in cs:
        print(c["id"], c["profile_field"], c["capability"] if "capability" in c else "-", "|", c["statement"])


if __name__ == "__main__":
    sys.exit(main())
