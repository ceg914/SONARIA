#!/usr/bin/env python3
"""트럼펫·호른 작곡 규칙의 계산기와 반례 탐색. 제품에 넣지 않는다.

  python docs/ike/tools/ike_brass_rules.py --inst trumpet --out docs/ike/trumpet/rule_search.json

규칙 쪽은 반음 덧셈과 승인된 값(이조, 음역의 끝)으로 계산한다. 정답 모형은 관 길이와 배음 번호에서 진동수를 구해 모든 운지를 센다.
모르는 것은 None(판단 보류)이다. 한 숨의 길이, 텅잉의 빠르기, 약음기를 바꾸는 시간은 승인된 숫자가 없어 늘 None이다.
"""
import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ike_rules import search  # noqa: E402

SHIFT = {"trumpet": -2, "horn": -7}  # 나는 음 - 적는 음 (TRP-I-001, HRN-I-001)
LOW = {"trumpet": 52, "horn": 35}  # 페달을 뺀 아래끝 (TRP-I-002, HRN-I-003)
TOP = {"trumpet": 86, "horn": 77}  # 자료가 적은 위끝. 물리적 한계가 아니다 (TRP-I-003, HRN-I-004)
# 밸브를 누르지 않은 관의 배음(나는 음). 7번은 낮게 나므로 뺀다. 첫 탐색에서 12·16번이 빠져 트럼펫 반례 24개가 나와 더했다
OPEN = {"trumpet": {"B♭": [58, 65, 70, 74, 77, 82, 84, 86, 89, 94]}, "horn": {"F": [41, 48, 53, 57, 60, 65, 67, 69, 72, 77], "B♭": [46, 53, 58, 62, 65, 70, 72, 74, 77, 82]}}


# ---- 규칙이 하는 말
def written(sounding: int, inst: str, old_bass_clef: bool = False) -> int:
    return sounding - SHIFT[inst] - (12 if old_bass_clef and inst == "horn" else 0)


def zone(sounding: int, inst: str) -> str:
    return "아래끝보다 낮음(페달·특수)" if sounding < LOW[inst] else "자료의 위끝보다 높음(주자에 따라)" if sounding > TOP[inst] else "음역 안"


def fingerings(sounding: int, inst: str) -> set:
    """(관, 내린 반음 0~6). 밸브 세 개로 내릴 수 있는 폭만 센다."""
    return {(t, p - sounding) for t, ps in OPEN[inst].items() for p in ps if 0 <= p - sounding <= 6}


def lips_only(a: int, b: int, inst: str):
    """같은 운지로 두 음을 낼 수 있는가(입술만으로 옮김). 음역 밖이면 None."""
    fa, fb = fingerings(a, inst), fingerings(b, inst)
    return None if not fa or not fb else bool(fa & fb)


def stopped_finger(sounding: int) -> int:
    """핸드 스토핑으로 이 소리를 내려면 짚는 음(나는 음으로). 호른만."""
    return sounding - 1


def seconds_needed(what: str):
    """한 숨, 텅잉 빠르기, 약음기 교체, 휴식의 길이. 승인된 숫자가 없다."""
    return None


# ---- 정답 모형: 관 길이 -> 진동수. 밸브 1·2·3은 온음·반음·온음 반만큼 관을 늘인다고 본다
C = 34300.0
F0 = {"trumpet": {"B♭": 116.541}, "horn": {"F": 43.654, "B♭": 58.270}}  # 열린 관의 기본음(Hz)
midi = lambda f: 69 + 12 * math.log2(f / 440)  # noqa: E731


def tubes(inst):
    for t, f in F0[inst].items():
        length = C / (2 * f)
        for v in range(8):
            steps = 2 * (v & 1) + (v >> 1 & 1) + 3 * (v >> 2 & 1)
            yield t, v, C / (2 * length * 2 ** (steps / 12))


def physical(inst, top):
    """음마다 (관, 밸브 조합)의 집합. 기본음(페달)과 7·11·13·14번 배음은 뺀다."""
    out = {}
    for t, v, f in tubes(inst):
        for n in (2, 3, 4, 5, 6, 8, 9, 10, 12, 16):
            m = midi(f * n)
            if abs(m - round(m)) < 0.2 and round(m) <= top:
                out.setdefault(round(m), set()).add((t, v))
    return out


def run(inst: str) -> dict:
    top = TOP[inst]
    real, out = physical(inst, top), {}
    ratio = {"trumpet": 2 ** (2 / 12), "horn": 2 ** (7 / 12)}[inst]  # 관이 C 악기보다 긴 비
    ok = lambda s: abs(midi(440 * 2 ** ((written(s, inst) - 69) / 12) / ratio) - s) < 1e-6  # noqa: E731
    out["이조"] = {"question": "적는 음을 C 악기보다 긴 관으로 불면 바라던 음이 나는가", **search(range(30, 90), lambda s: True, ok)}
    out["아래끝"] = {"question": "음역의 아래끝이 밸브 조합과 배음(2번부터)으로 낼 수 있는 가장 낮은 음과 같은가. 모든 음이 빠짐없이 나는가",
                  **search(range(LOW[inst] - 8, top + 1), lambda s: zone(s, inst) != "아래끝보다 낮음(페달·특수)", lambda s: s in real)}
    pairs = [(a, b) for a in range(LOW[inst], top + 1) for b in range(a + 1, top + 1)]
    out["입술만으로 옮기기"] = {"question": "같은 운지로 낼 수 있다고 한 두 음이 정말 같은 관에서 나는가", **search(pairs, lambda p: lips_only(*p, inst), lambda p: bool(real.get(p[0], set()) & real.get(p[1], set())))}
    if inst == "horn":
        out["핸드 스토핑"] = {"question": "반음 낮게 짚고 막으면(반음 높아짐) 바라던 음이 나는가", **search(range(35, 78), lambda s: True, lambda s: abs(midi(440 * 2 ** ((stopped_finger(s) - 69) / 12) * 2 ** (1 / 12)) - s) < 1e-6)}
        out["옛 낮은음자리표"] = {"question": "옛 방식으로 적은 음이 완전4도 위로 나는가", **search(range(35, 60), lambda s: True, lambda s: s - written(s, inst, True) == 5)}
    out["숫자를 모를 때"] = {"question": "승인된 숫자가 없으면 판단을 미루는가", "answers": [seconds_needed(x) for x in ("한 숨", "텅잉", "약음기 교체", "휴식")]}
    return {"schema": "ike.rule_search.v2", "instrument": inst, "model": {"assumed": {"open_fundamental_hz": F0[inst], "valve_semitones": [2, 1, 3]}, "status": "열린 관의 기본음은 TOR의 말(트럼펫은 적는 음 C3, 호른은 F1과 B♭1)이다. " + ("밸브의 반음 수는 TRP-I-010이다" if inst == "trumpet" else "호른 밸브의 반음 수는 자료에서 확인하지 못해 가정했다") + ". 조합했을 때의 음정 오차는 고친 것으로 본다"}, "results": out}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inst", choices=SHIFT, required=True)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    d = run(a.inst)
    if a.out:
        a.out.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    print({k: {x: v[x] for x in ("cases", "judged", "blocks_possible", "passes_impossible", "examples") if x in v} for k, v in d["results"].items()})


if __name__ == "__main__":
    main()
