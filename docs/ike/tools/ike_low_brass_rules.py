#!/usr/bin/env python3
"""트롬본·튜바 작곡 규칙의 계산기와 반례 탐색. 제품에 넣지 않는다.

  python docs/ike/tools/ike_low_brass_rules.py --inst trombone --out docs/ike/trombone/rule_search.json

규칙 쪽은 승인된 값(기본음 B♭1, 자리 일곱, 한 자리에 반음, 글리산도 폭 증4도)과 배음의 반음 표로 계산한다.
정답 모형은 관 길이를 조금씩 늘이며 배음의 진동수를 구한다. F 밸브는 넣지 않는다(기본 프로필).
튜바는 기본 조가 미확인이라 운지를 계산하지 않는다. 모르는 것은 None(판단 보류)이다.
"""
import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ike_rules import search  # noqa: E402

OPEN = 34  # B♭1 (TBN-I-002)
POSITIONS = 7  # TBN-I-011
# 배음이 기본음보다 몇 반음 위인가. 7번은 평균율보다 31센트 낮아 1번 자리에서는 쓰지 않는다
STEPS = {1: 0, 2: 12, 3: 19, 4: 24, 5: 28, 6: 31, 7: 34, 8: 36, 9: 38, 10: 40}
ZONES = {"trombone": [(28, 31, "페달 톤, 까다로운 쪽"), (32, 34, "페달 톤"), (35, 39, "F 밸브 없이는 없는 음"), (40, 70, "음역 안"), (71, 127, "B♭4보다 높음(위끝 미확인)")],
         "tuba": [(23, 25, "보통 쓰는 아래끝보다 낮음(주자에 따라)"), (26, 65, "음역 안"), (66, 127, "F4보다 높음(주자에 따라)")]}


def zone(note: int, inst: str) -> str:
    return next((z for a, b, z in ZONES[inst] if a <= note <= b), "자료가 말하는 가장 낮은 음보다 낮음")


def positions(note: int) -> set:
    """(자리, 배음). 7번 배음은 1번 자리에서 음이 낮으므로 뺀다."""
    out = {(1 + OPEN + s - note, n) for n, s in STEPS.items()}
    return {(p, n) for p, n in out if 1 <= p <= POSITIONS and not (n == 7 and p == 1)}


def slide_gliss(a: int, b: int) -> bool:
    """두 음을 슬라이드만으로 끊지 않고 이을 수 있는가. 같은 배음에 두 음이 모두 있어야 한다."""
    return bool({n for _, n in positions(a)} & {n for _, n in positions(b)})


def same_position(a: int, b: int) -> bool:
    """슬라이드를 두고 입술만으로 옮길 수 있는가. 7번 배음은 자리가 조금 달라 세지 않는다."""
    f = lambda x: {p for p, n in positions(x) if n != 7}  # noqa: E731
    return bool(f(a) & f(b))


def fingering(note: int, inst: str = "tuba"):
    """튜바의 운지. 기본 조가 미확인이라 답하지 않는다(TUB-I-002)."""
    return None


def seconds_needed(what: str):
    """한 숨, 텅잉 빠르기, 약음기 교체, 휴식의 길이. 승인된 숫자가 없다."""
    return None


# ---- 정답 모형: 관 길이 -> 진동수
C, F0, FINE = 34300.0, 58.270, 100  # 음속(cm/s), 열린 관의 기본음(Hz), 반음 하나를 나눈 수. 처음에 20으로 두었더니 반올림 탓에 반례 3개가 나왔다
midi = lambda f: 69 + 12 * math.log2(f / 440)  # noqa: E731


def reach(top: int = 77) -> dict:
    """음마다 {배음: 그 음에 가장 가까운 슬라이드 위치(반음)}. 관 길이는 열린 길이의 2^(6/12)배까지 늘인다."""
    base, out = C / (2 * F0), {}
    for n in range(1, 11):
        for k in range(6 * FINE + 1):
            m = midi(n * C / (2 * base * 2 ** (k / FINE / 12)))
            err = abs(m - round(m))
            if err <= 0.2 and round(m) <= top and err < out.get(round(m), {}).get(n, (9, 0))[0]:
                out.setdefault(round(m), {})[n] = (err, k / FINE)
    return out


def run(inst: str) -> dict:
    out = {}
    if inst == "trombone":
        real, top = reach(), 77
        out["빈 음"] = {"question": "F 밸브 없이 없다고 한 음이 정말 어느 자리·배음에서도 안 나는가. 나머지는 모두 나는가",
                       **search(range(28, top + 1 - 3), lambda s: zone(s, inst) != "F 밸브 없이는 없는 음", lambda s: s in real)}
        pairs = [(a, b) for a in range(28, 75) for b in range(a + 1, 75) if a in real and b in real]
        out["슬라이드 글리산도"] = {"question": "이을 수 있다고 한 두 음이 한 배음에서 관 길이만 바꿔 이어지는가", **search(pairs, lambda p: slide_gliss(*p), lambda p: bool(set(real[p[0]]) & set(real[p[1]])))}
        same = lambda p: any(abs(x[1] - y[1]) <= 0.2 for n, x in real[p[0]].items() for m, y in real[p[1]].items() if n != m and 7 not in (n, m))  # noqa: E731
        out["자리를 두고 옮기기"] = {"question": "같은 자리에서 난다고 한 두 음이 거의 같은 관 길이(반음의 1/5 안)에서 나는가", **search(pairs, lambda p: same_position(*p), same)}
        out["자료의 예"] = {"question": "TOR가 이을 수 없다고 든 D♯3-F♯3, 백과가 든 B♭3의 1번·5번 자리", "D♯3-F♯3": slide_gliss(51, 54), "B♭3 자리": sorted(p for p, _ in positions(58))}
    else:
        out["운지"] = {"question": "기본 조가 미확인이면 운지를 답하지 않는가", "answers": [fingering(n) for n in (26, 38, 50, 62)]}
    out["숫자를 모를 때"] = {"question": "승인된 숫자가 없으면 판단을 미루는가", "answers": [seconds_needed(x) for x in ("한 숨", "텅잉", "약음기 교체", "휴식")]}
    return {"schema": "ike.rule_search.v2", "instrument": inst, "model": {"assumed": {"open_fundamental_hz": F0, "slide_max_ratio": round(2 ** 0.5, 4), "f_attachment": False} if inst == "trombone" else {}, "status": "이상적인 배음으로 셈한 모형이다. 실제 악기의 음정과 연주의 쉽고 어려움은 넣지 않았다" if inst == "trombone" else "운지의 정답 모형이 없다. 튜바의 조가 미확인이다"}, "results": out}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inst", choices=ZONES, required=True)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    d = run(a.inst)
    if a.out:
        a.out.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    print({k: {x: y for x, y in v.items() if x != "question"} for k, v in d["results"].items()})


if __name__ == "__main__":
    main()
