#!/usr/bin/env python3
"""주장 데이터에서 배포 데이터를 만든다. 손으로 고치지 않는다.

  python docs/ike/tools/ike_release.py docs/ike/flute/claims.json docs/ike/flute/flute_release.json
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

USAGE = ("근거가 확인된 값만 담았다. not_released에 있는 항목은 '없음'이 아니라 '미확인'이다. conditional은 conditions를 함께 써야 한다. "
         "연주법을 쓸 수 있는지는 capability_matrix의 usable로만 판단한다. 제품 반영은 STEP 3의 별도 작업이다.")


def build(d: dict, origin: dict) -> dict:
    layers = {k: [] for k in ("physical", "performance", "patch", "engine")}
    out = []
    for c in d["claims"]:
        reviewed = c["review"]["wording_rev"] == c["wording_rev"] and c["review"]["state"] != "unreviewed"
        if c["verdict"] in ("approved", "conditional") and reviewed:
            e = {"claim_id": c["id"], "field": c["profile_field"], "tier": c["tier"], "verdict": c["verdict"], "statement": c["statement"],
                 "value": c["approved_value"], "scope": c["scope"], "conditions": c["conditions"]}
            e.update({k: c[k] for k in ("capability", "engine") if k in c})
            layers[c["layer"]].append(e)
        else:
            out.append({"claim_id": c["id"], "statement": c["statement"], "verdict": c["verdict"],
                        "why": c.get("hold_reason") or ("현재 문장 미검토" if not reviewed else c["verdict"]), "needed": c.get("needed", "")})
    return {"schema": "ike.release.v2", "instrument": d["instrument"], "profile_id": d["profile_id"], "criteria_version": d["criteria_version"],
            "generated_from": origin, "usage_note": USAGE, "layers": layers, "capability_matrix": d["capability_matrix"], "not_released": out,
            "limitations": d.get("limitations", [])}


if __name__ == "__main__":
    src, dst = map(Path, sys.argv[1:3])
    raw = src.read_bytes()
    d = json.loads(raw)
    r = build(d, {"file": src.name, "sha256": hashlib.sha256(raw).hexdigest(), "revision": d["revision"]})
    dst.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    print({k: len(v) for k, v in r["layers"].items()}, "미배포", len(r["not_released"]))
