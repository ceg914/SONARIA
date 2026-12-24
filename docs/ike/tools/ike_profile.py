#!/usr/bin/env python3
"""공통 배포 데이터와 악기 배포 데이터를 잇는다. 값마다 어느 데이터에서 왔는지 적고, 악기의 말이 공통의 말보다 먼저다.

  python docs/ike/tools/ike_profile.py grand_piano docs/ike/grand_piano/profile_linked.json

새 사실을 만들지 않는다. 연결은 schema/ike_profile_links.json에 있고, 배포되지 않은 주장은 잇지 않는다.
실제 악기의 기능(instrument)과 음원의 기능(patches)은 다른 칸이다.
"""
import json
import sys
from pathlib import Path

IKE = Path(__file__).resolve().parents[1]
load = lambda p: json.loads((IKE / p).read_text(encoding="utf-8"))  # noqa: E731


def build(inst: str, links=None, common=None, own=None) -> dict:
    links = links or load("schema/ike_profile_links.json")
    k = links["instruments"][inst]
    common, own = common or load(k["common"]), own or load(k["own"])
    fact = {n: {e["claim_id"]: e for v in d["layers"].values() for e in v} for n, d in (("common", common), ("own", own))}
    fields, dropped = {}, []
    for f in links["fields"]:
        m = k["fields"].get(f, {})
        entries = []
        for origin, ids in (("own", m.get("own", [])), ("common", m.get("common", []))):
            for i in ids:
                e = fact[origin].get(i)
                if e is None:
                    dropped.append({"field": f, "claim_id": i, "why": "배포되지 않음"})
                    continue
                x = {"claim_id": i, "origin": origin, "statement": e["statement"], "value": e["value"], "verdict": e["verdict"], "conditions": list(e["conditions"])}
                if origin == "common":
                    if i in m.get("overridden", {}):
                        x["overridden_by"] = m["overridden"][i]
                    x["conditions"] += m.get("limits", {}).get(i, [])
                entries.append(x)
        fields[f] = {"status": "linked" if entries else "unconfirmed", "entries": entries, **({"note": m["note"]} if "note" in m else {})}
    own_voices, base = own["application"]["polyphony"]["voices"], common["application"]["polyphony"]["voices"]
    inherit = own_voices["texture"] == "unconfirmed" and own_voices["max_voices"]["status"] == "unconfirmed"
    v = {**(base if inherit else own_voices), "origin": "common" if inherit else "own"}
    limits = {n: v.pop(n) for n in ("patch_limit", "engine_limit")}
    rules = [{"id": r["id"], "origin": o, "enforcement": r["enforcement"], "rule": r["rule"], **({"overridden_by": k["rules_overridden"][r["id"]]} if r["id"] in k["rules_overridden"] else {})}
             for o, p in (("own", k["own_rules"]), ("common", k["common_rules"])) for r in load(p)["rules"]]
    kinds = {p["id"]: p for p in load(links["patch_support"])["patches"]}
    return {"schema": "ike.profile_linked.v1", "instrument": inst, "generated_from": {n: {"file": k[n], "sha256": d["generated_from"]["sha256"]} for n, d in (("common", common), ("own", own))},
            "how_to_read": "entries는 악기의 말(own)이 먼저다. overridden_by가 있는 공통 주장은 그 악기에서는 악기의 주장으로 읽는다. status가 unconfirmed이면 없음이 아니라 모름이다",
            "instrument_facts": fields, "voices": v, "rules": rules,
            "sound_side": {"note": "음원과 엔진의 이야기다. 실제 악기의 기능으로 읽지 않는다", **limits, "patches": [{n: kinds[i].get(n) for n in ("id", "name", "kind", "features")} for i in k["patches"]]},
            "not_linked": dropped}


if __name__ == "__main__":
    out = build(sys.argv[1])
    Path(sys.argv[2]).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(out["instrument"], {f: (v["status"], len(v["entries"])) for f, v in out["instrument_facts"].items()}, out["voices"]["texture"], len(out["rules"]), "잇지 않음", out["not_linked"])
