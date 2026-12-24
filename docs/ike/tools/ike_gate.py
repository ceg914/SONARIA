#!/usr/bin/env python3
"""배포 데이터를 읽는 유일한 통로(프로토콜 14장). 확인되지 않은 값은 값 대신 제한을 돌려준다.

  python docs/ike/tools/ike_gate.py docs/ike/flute/flute_release.json --profile resources/instrument_profiles/flute.json

STEP 3에서 제품과 AI 편곡이 악기 지식을 쓸 때 따를 계약이다. 지금 제품은 이 데이터를 읽지 않는다.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ike_release import RULES  # noqa: E402


def read(release: dict, *, profile: dict | None = None, user: dict | None = None) -> dict:
    """{"facts": {필드: 값 목록}, "restrictions": {필드: 제한}, "ignored_profile": {필드: 버린 값}, "user": {필드: 값}}

    profile: 제품의 초안 프로필. 사실의 근거로 쓰지 않고, 규칙이 있는 필드에 값이 있으면 무엇을 버렸는지만 알린다.
    user: 사용자가 이 프로젝트에 직접 정한 값. 제한을 풀지만 facts에는 넣지 않는다.
    """
    if release.get("schema") not in ("ike.release.v3", "ike.release.v4"):
        raise ValueError("적용 제한이 없는 배포 데이터는 쓰지 않는다: " + str(release.get("schema")))
    unknown = set(user or {}) - set(RULES)
    if unknown:
        raise ValueError(f"규칙이 없는 필드: {sorted(unknown)}")
    facts, limits = {}, {}
    for field, rule in RULES.items():
        a = release["application"].get(field)
        if a and a["status"] in ("usable", "usable_with_conditions") and a["values"]:
            facts[field] = a["values"]
        elif field not in (user or {}):
            limits[field] = {"why": (a or {}).get("why", "배포 데이터에 없음"), "forbidden": rule["forbidden"], "instead": rule["instead"]}
    ignored = {k: v for k, v in (profile or {}).items() if k in RULES}
    # 동시 발음의 상태는 값이 확인되지 않았을 때도 함께 준다. 옛 배포 파일에는 없다
    voices = (release["application"].get("polyphony") or {}).get("voices")
    return {"facts": facts, "restrictions": limits, **({"voices": voices} if voices else {}), "ignored_profile": ignored, "user": dict(user or {})}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("release", type=Path)
    ap.add_argument("--profile", type=Path)
    a = ap.parse_args()
    load = lambda p: json.loads(p.read_text(encoding="utf-8")) if p else None  # noqa: E731
    print(json.dumps(read(load(a.release), profile=load(a.profile)), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
