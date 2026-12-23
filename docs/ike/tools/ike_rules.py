"""작곡 규칙의 공통 검사: 강제 수준이 근거보다 세지 않은가, 규칙 문장에 반례가 있는가. 악기마다의 계산기가 불러 쓴다."""
from __future__ import annotations

LEVELS = ("hard", "conditional", "advisory", "none")


def level_allowed(rule: dict, claims: dict) -> str:
    """근거 주장으로 허용되는 가장 센 강제 수준(시험 계획 5장)."""
    cs = [claims[i] for i in rule["claims"]]
    lit = [c for c in cs if c["layer"] in ("physical", "performance")]
    if not cs:
        return "none"
    reviewed = all(c["review"]["state"] in ("reviewed", "script_read") and c["review"]["wording_rev"] == c["wording_rev"] for c in cs)
    if not lit or rule.get("musical") or not reviewed or any(c["verdict"] not in ("approved", "conditional") for c in cs):
        return "advisory"
    return "hard" if all(c["verdict"] == "approved" for c in cs) else "conditional"


def check_rules(rules: dict, data: dict) -> list[str]:
    claims, bad, seen = {c["id"]: c for c in data["claims"]}, [], set()
    for r in rules["rules"]:
        if r["id"] in seen:
            bad.append(f"{r['id']}: ID 중복")
        seen.add(r["id"])
        lost = [i for i in r["claims"] if i not in claims]
        if lost:
            bad.append(f"{r['id']}: 없는 주장 {lost}")
            continue
        top = level_allowed(r, claims)
        if LEVELS.index(r["enforcement"]) < LEVELS.index(top):
            bad.append(f"{r['id']}: {r['enforcement']}은 근거보다 세다(허용 {top})")
        layers = sorted({claims[i]["layer"] for i in r["claims"]})
        if sorted(r["layers"]) != layers:
            bad.append(f"{r['id']}: 계층 {r['layers']}가 근거의 계층 {layers}와 다르다")
    return bad


def search(cases, says, truth, show: int = 5) -> dict:
    """규칙 문장을 그대로 옮긴 판단(says)과, 근거 주장에서 따로 만든 판단(truth)을 모든 경우에 견준다.

    says와 truth는 True(된다)·False(안 된다)·None(말하지 않는다)을 낸다. 둘 다 말했는데 다르면 반례다.
    blocks_possible: 되는 것을 안 된다고 함. passes_impossible: 안 되는 것을 된다고 함.
    """
    out = {"cases": 0, "judged": 0, "blocks_possible": 0, "passes_impossible": 0, "examples": {"blocks_possible": [], "passes_impossible": []}}
    for c in cases:
        out["cases"] += 1
        a, b = says(c), truth(c)
        if a is None or b is None:
            continue
        out["judged"] += 1
        if a != b:
            k = "blocks_possible" if b else "passes_impossible"
            out[k] += 1
            if len(out["examples"][k]) < show:
                out["examples"][k].append(c if isinstance(c, (int, str, dict)) else list(c))
    return out


def found(r: dict) -> int:
    return r["blocks_possible"] + r["passes_impossible"]
