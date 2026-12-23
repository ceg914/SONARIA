#!/usr/bin/env python3
"""악기 지식 하나에 여러 음원 패치, 패치 하나에 여러 프리셋을 잇는 표(docs/ike/common/knowledge_map.json)의 검사와 조회.

  python docs/ike/tools/ike_map.py                          # 연결 검사
  python docs/ike/tools/ike_map.py --show vsco2ce.flute_susvib   # 그 음원에서 되는 것과 안 되는 것

규칙:
- 악기 지식(I)은 profile_id마다 한 번만 조사한다. 패치와 프리셋은 그것을 가리키기만 하고 고쳐 쓰지 못한다.
- 패치에는 자기 측정(P·E)만 있다. 같은 악기의 다른 패치에서 잰 값을 물려받지 않는다.
- kinship: same_instrument(그 악기를 녹음함) / substitute(GM 음색처럼 비슷한 소리로 대신함). substitute는 실제 녹음으로 세지 않고, 재기 전에는 능력이 모두 unknown이다.
- 프리셋은 패치에 이펙터와 설정을 더한 것이다. 새 조사를 만들지 않는다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
MAP = REPO / "docs/ike/common/knowledge_map.json"
load = lambda p: json.loads((REPO / p).read_text(encoding="utf-8"))  # noqa: E731


def check(d: dict) -> list[str]:
    bad, know, patches = [], {}, {}
    for k in d["knowledge"]:
        if k["profile_id"] in know:
            bad.append(f"{k['profile_id']}: 같은 악기 지식이 두 번 있음")
        know[k["profile_id"]] = k
        if k["data"]:
            if not (REPO / k["data"]).is_file():
                bad.append(f"{k['profile_id']}: {k['data']}이 없음")
            elif load(k["data"])["profile_id"] != k["profile_id"]:
                bad.append(f"{k['profile_id']}: 데이터의 profile_id가 다름")
        elif k["status"] != "not_researched":
            bad.append(f"{k['profile_id']}: 데이터가 없는데 상태가 {k['status']}")
    for p in d["patches"]:
        i = p["patch_id"]
        if i in patches:
            bad.append(f"{i}: 패치 ID 중복")
        patches[i] = p
        if p["knowledge"] not in know:
            bad.append(f"{i}: 없는 악기 지식 {p['knowledge']}")
        if p["kinship"] == "same_instrument" and not p["recorded_instrument"]:
            bad.append(f"{i}: 실제 녹음이라면서 무엇을 녹음했는지 적지 않음")
        if p["kinship"] == "substitute" and (p["recorded_instrument"] or p["claims"]):
            bad.append(f"{i}: 대체 음색을 실제 녹음이나 측정된 능력으로 적음")
        if p["measurement"]:
            m = load(p["measurement"])
            if m["patch_sha256"] != p["sha256"]:
                bad.append(f"{i}: 다른 파일을 잰 결과를 가리킴")
        elif p["claims"]:
            bad.append(f"{i}: 재지 않았는데 측정 주장이 있음")
        if p["claims"]:
            cs = load(p["claims"])
            layers = cs.get("layers") or {}
            own = [c for c in cs["claims"] if c["layer"] in ("physical", "performance")] if "claims" in cs else []
            if own:
                bad.append(f"{i}: 패치 데이터에 악기 지식 {len(own)}개가 들어 있음(악기 쪽에 한 번만 둔다)")
            if layers and cs["profile_id"] != p["knowledge"]:
                bad.append(f"{i}: 주장 데이터의 악기가 다름")
    for q in d["presets"]:
        if q["patch"] not in patches:
            bad.append(f"{q['preset_id']}: 없는 패치 {q['patch']}")
        if set(q) - {"preset_id", "patch", "settings", "example"}:
            bad.append(f"{q['preset_id']}: 프리셋에 악기나 음원의 사실을 적음")
    return bad


def measured(p: dict) -> dict:
    """이 패치에서 잰 것만."""
    if not p["claims"]:
        return {}
    cs = load(p["claims"])
    items = cs["claims"] if "claims" in cs else [{"profile_field": e["field"], **e} for k in ("patch", "engine") for e in cs["layers"][k]]
    return {c["profile_field"]: {"capability": c.get("capability", "unknown"), "statement": c["statement"]} for c in items}


def show(d: dict, pid: str) -> dict:
    p = next(x for x in d["patches"] if x["patch_id"] == pid)
    k = next(x for x in d["knowledge"] if x["profile_id"] == p["knowledge"])
    facts = [e for layer in ("physical", "performance") for e in load(k["data"])["layers"][layer]] if k["data"] else []
    return {"patch": pid, "kinship": p["kinship"], "instrument_facts_shared": len(facts), "instrument": k["profile_id"], "shared_with": [x["patch_id"] for x in d["patches"] if x["knowledge"] == p["knowledge"] and x is not p],
            "measured_on_this_patch": measured(p), "not_measured": not p["claims"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--show")
    a = ap.parse_args()
    d = json.loads(MAP.read_text(encoding="utf-8"))
    if a.show:
        print(json.dumps(show(d, a.show), ensure_ascii=False, indent=1))
        return 0
    bad = check(d)
    n = {k: sum(p["kinship"] == k for p in d["patches"]) for k in ("same_instrument", "substitute")}
    print("\n".join(bad) or f"연결 오류 0. 악기 지식 {len(d['knowledge'])}개, 패치 {len(d['patches'])}개(실제 녹음 {n['same_instrument']}, 대체 {n['substitute']}), 프리셋 예시 {len(d['presets'])}개")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
