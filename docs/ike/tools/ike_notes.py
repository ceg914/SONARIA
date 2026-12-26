"""음이름과 MIDI 번호. MIDI 60 = C4(TD-73).

받는 것: 음이름 한 글자(대소문자 안 가림) + #, b, ♯, ♭ 가운데 하나까지 + 옥타브 -1~9. 또는 0~127의 정수. 앞뒤 빈칸은 뗀다.
이명동음은 같은 번호가 된다(C#4 = Db4 = 61, B#3 = C4, Cb4 = B3).
받지 않는 것: 빈 값, 겹임시표, 옥타브 없는 이름, 소수, 독일식 이름(H), 0~127 밖. ValueError를 내고 다른 음으로 바꾸지 않는다.
"""
import re

SEMI = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}
ACC = {"": 0, "#": 1, "♯": 1, "b": -1, "♭": -1}


def to_midi(s) -> int:
    if isinstance(s, bool) or not isinstance(s, (str, int)):
        raise ValueError(f"음이름이 아님: {s!r}")
    t = str(s).strip()
    if re.fullmatch(r"[0-9]{1,3}", t):
        n = int(t)
    elif m := re.fullmatch(r"([A-Ga-g])([#♯b♭]?)(-1|[0-9])", t):
        n = SEMI[m[1].lower()] + ACC[m[2]] + (int(m[3]) + 1) * 12
    else:
        raise ValueError(f"음이름이 아님: {s!r}")
    if not 0 <= n <= 127:
        raise ValueError(f"MIDI 범위 밖: {s!r} = {n}")
    return n
