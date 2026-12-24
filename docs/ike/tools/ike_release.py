#!/usr/bin/env python3
"""주장 데이터에서 배포 데이터를 만든다. 손으로 고치지 않는다.

  python docs/ike/tools/ike_release.py docs/ike/flute/claims.json docs/ike/flute/flute_release.json
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

RULES = json.loads((Path(__file__).resolve().parents[1] / "schema" / "ike_application_rules.json").read_text(encoding="utf-8"))["fields"]
VOICES = json.loads((Path(__file__).resolve().parents[1] / "schema" / "ike_voice_states.json").read_text(encoding="utf-8"))
USAGE = ("근거가 확인된 값만 담았다. not_released에 있는 항목은 '없음'이 아니라 '미확인'이다. conditional은 conditions를 함께 써야 한다. "
         "AI와 제품은 application의 status를 먼저 본다. restricted인 필드는 다른 곳에 값이 있어도 그 값으로 채우지 않는다. "
         "연주법을 쓸 수 있는지는 capability_matrix의 usable로만 판단한다. 제품 반영은 STEP 3의 별도 작업이다.")


def wording_reviewed(c: dict) -> bool:
    """현재 문장을 쓴 세션이 아닌 세션이 읽었는가. 측정 주장은 스크립트만으로는 부족하다(프로토콜 8장)."""
    r = c["review"]
    return r["wording_rev"] == c["wording_rev"] and r["state"] == ("script_read" if c["tier"] == "M" else "reviewed")


def released(c: dict) -> bool:
    return c["verdict"] in ("approved", "conditional") and wording_reviewed(c)


def voices(d: dict) -> dict:
    """동시 발음의 상태. 악기, 음원, 엔진을 따로 적는다. 근거 주장이 배포되지 않으면 미확인으로 내린다(TD-56)."""
    s = VOICES["instruments"].get(d["instrument"], {})
    out = {c["id"] for c in d["claims"] if c["layer"] in ("physical", "performance") and released(c)}
    backed = lambda ids: bool(ids) and set(ids) <= out  # noqa: E731
    texture = s.get("texture", "unconfirmed") if backed(s.get("texture_claims")) else "unconfirmed"
    m = s.get("max_voices")
    top = {"status": "confirmed", **m} if m and backed(m["claims"]) else {"status": "unconfirmed", "guide": VOICES["max_unconfirmed"]}
    e = {"texture": texture, "texture_claims": s.get("texture_claims", []) if texture != "unconfirmed" else [], "guide": VOICES["inherited"] if "inherits" in s and texture == "unconfirmed" else VOICES["texture"][texture],
         "max_voices": top, "patch_limit": VOICES["patch_limit"], "engine_limit": VOICES["engine_limit"]}
    return {**e, **{k: s[k] for k in ("inherits", "note") if k in s}}


def application(d: dict) -> dict:
    """필드마다 쓸 수 있는지(프로토콜 14장). 값은 배포되는 문헌 주장에서만 온다."""
    out = {}
    # 하위 필드(physical_limits.x)는 v4 데이터에서만 읽는다. 이전 악기의 배포 파일은 바뀌지 않는다
    top = (lambda f: re.split(r"[\[.]", f)[0]) if d["criteria_version"] == "v4" else (lambda f: f.split("[")[0])
    for field, rule in RULES.items():
        # 연주법을 말하는 주장은 어느 필드에 있든 techniques에서 다룬다(예: 멀티포닉은 동시 발음 수가 아니다)
        cs = [c for c in d["claims"] if c["layer"] in ("physical", "performance") and c["claim_type"] == "fact"
              and (field == "techniques" if "technique" in c else top(c["profile_field"]) == field)]
        ok = [c for c in cs if released(c)]
        if field == "techniques":
            usable = {r["instrument_claim"]: r["technique"] for r in d["capability_matrix"] if r["usable"] is True}
            ok = [c for c in ok if c["id"] in usable]
            values = [{"claim_id": c["id"], "field": field, "value": usable[c["id"]], "conditions": c["conditions"]} for c in ok]
        else:
            values = [{"claim_id": c["id"], "field": c["profile_field"], "value": c["approved_value"], "conditions": c["conditions"]} for c in ok]
        parts = [[c for c in ok if field == "techniques" or not p or c["profile_field"] == field + p] for p in rule["parts"]]
        e = {"unconfirmed": sorted(c["id"] for c in cs if c not in ok)}
        if all(parts):
            plain = all(any(c["verdict"] == "approved" for c in p) for p in parts)
            if d["criteria_version"] == "v4":  # 값 가운데 조건부가 하나라도 있으면 조건을 함께 읽게 한다
                plain = all(c["verdict"] == "approved" for c in ok)
            e.update(status="usable" if plain else "usable_with_conditions", values=values)
        else:
            why = "쓸 수 있다고 확인된 연주법이 없음" if field == "techniques" and cs else "보류되었거나 검토되지 않은 주장뿐" if cs else "이 필드를 다룬 주장이 없음"
            if field == "techniques" and d["criteria_version"] == "v4" and any(released(c) for c in cs):
                why = "악기에서 확인된 연주법은 layers.performance에 있다. 음원에서 되는지가 이 데이터에 붙지 않아 자동으로 쓰지 않는다"
            if ok:
                why = "일부만 확인됨"
            e.update(status="restricted", values=[], why=why, forbidden=rule["forbidden"], instead=rule["instead"])
        if field == "polyphony":
            e["voices"] = voices(d)
        out[field] = e
    return out


def dependence(d: dict) -> dict:
    """단체마다 그 단체를 쓴 배포 주장과, 빼면 기준에 못 미치는 배포 주장(프로토콜 4판 3-3). 문헌 주장만 센다."""
    import ike_validate as V
    src = {s["source_id"]: s for s in d["sources"]}
    cs = [c for c in d["claims"] if c["layer"] in V.LITERATURE and released(c)]
    out = {}
    for g in sorted({g for c in cs for g in V.groups(c, src)}):
        use = [c["id"] for c in cs if g in V.groups(c, src)]
        less = lambda c: {**c, "evidence": [e for e in c["evidence"] if (e.get("origin_group") or src[e["source_id"]]["origin_group"]) != g]}  # noqa: B023, E731
        need = [c["id"] for c in cs if c["id"] in use and not V.meets_tier(less(c), src, d["criteria_version"])[0]]
        out[g] = {"used_by": len(use), "used_ratio": round(len(use) / len(cs), 3), "fails_without": len(need), "fails_ratio": round(len(need) / len(cs), 3), "claims": need}
    return {"released_literature_claims": len(cs), "groups": out}


def build(d: dict, origin: dict) -> dict:
    layers = {k: [] for k in ("physical", "performance", "patch", "engine")}
    out = []
    for c in d["claims"]:
        if released(c):
            e = {"claim_id": c["id"], "field": c["profile_field"], "tier": c["tier"], "verdict": c["verdict"], "statement": c["statement"],
                 "value": c["approved_value"], "scope": c["scope"], "conditions": c["conditions"]}
            e.update({k: c[k] for k in ("capability", "engine", "nature") if k in c})
            layers[c["layer"]].append(e)
        else:
            out.append({"claim_id": c["id"], "statement": c["statement"], "verdict": c["verdict"],
                        "why": c.get("hold_reason") or ("현재 문장 미검토" if not wording_reviewed(c) else c["verdict"]), "needed": c.get("needed", "")})
    v4 = {"source_dependence": dependence(d)} if d["criteria_version"] == "v4" else {}
    return {"schema": "ike.release.v4" if v4 else "ike.release.v3", "instrument": d["instrument"], "profile_id": d["profile_id"], "criteria_version": d["criteria_version"],
            "generated_from": origin, "usage_note": USAGE, "layers": layers, "application": application(d), "capability_matrix": d["capability_matrix"],
            "not_released": out, "limitations": d.get("limitations", []), **v4}


if __name__ == "__main__":
    src, dst = map(Path, sys.argv[1:3])
    raw = src.read_bytes()
    d = json.loads(raw)
    r = build(d, {"file": src.name, "sha256": hashlib.sha256(raw).hexdigest(), "revision": d["revision"]})
    dst.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    print({k: len(v) for k, v in r["layers"].items()}, "미배포", len(r["not_released"]), "제한", [k for k, v in r["application"].items() if v["status"] == "restricted"])
