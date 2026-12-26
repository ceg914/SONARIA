#!/usr/bin/env python3
"""작곡 규칙을 근거 주장과 견준다(P2-F.1). 규칙에 check 칸이 있는 파일에만 쓴다. ike_validate.py가 부르거나 혼자 돌린다.

  python docs/ike/tools/ike_rule_check.py docs/ike/double_bass/composition_rules.json docs/ike/double_bass/research.json [--patch-claims 음원주장.json] [--links profile_links.json]
  python docs/ike/tools/ike_rule_check.py ... --stamp        # 근거의 지금 상태를 check.evidence에 적는다. 검토 상태는 바꾸지 않는다

이미 있는 칸을 그대로 쓴다: id, claims, layers, enforcement, about, nature, setting, 파일 머리의 instrument, profile_id.
check 칸:
  structures  이 규칙이 말하는 악기 구조. standard, extension, five_string, solo_tuning, fifths_tuning, any
  exclusions  적용하지 않는 구조. 규칙 문장에 그 조건이 보여야 한다(marks)
  conditions  [{claim, n, mark}] 근거 주장의 n번째 조건이 규칙 문장의 mark라는 말로 들어 있다
              규칙이 그 조건과 상관없으면 mark 대신 skip에 까닭을 적는다. 읽어서 볼 것에 들어간다
  marks       규칙 문장에 꼭 있어야 하는 말
  pitch_domain  sounding(나는 음), written(적는 음), none
  values      [{value, claim, path | derived}] 규칙 문장의 수가 어디서 왔는가. derived는 "28-1" 같은 식
  attribution [{claim, group, name}] 비백과 단체 하나에만 기대는 근거. name이 문장에 이름을 적는 단체면 규칙이나 덧붙임에도 있어야 한다
  support     {claim, says} 음원의 지원 여부를 말하는 규칙. says는 present, partial, absent, unknown
  evidence    {주장: {verdict, wording_rev, sha}} 검토한 때의 근거
  review      {state, ref, rule_sha} state는 reviewed, needs_reread, not_reviewed

기계는 문장의 뜻을 가르지 못한다. 결과의 manual은 사람이나 다른 세션이 읽어야 하는 것이다. 오류 0은 규칙이 맞다는 뜻이 아니다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

NAMES = {"philharmonia": ("Hugill", "Philharmonia"), "stevens": ("Stevens",), "tor": ("TOR",), "wikipedia": ("위키백과", "백과"), "yamaha": ("Yamaha",)}
SCOPE_WORDS = (("익스텐션 없", "standard"), ("익스텐션을 단", "extension"), ("5현", "five_string"), ("독주 조율", "solo_tuning"), ("5도 조율", "fifths_tuning"))
STRUCTURAL = ("open_strings", "range_general_midi[0]")
ABSENT = re.compile(r"지원하지 않|지원 안|낼 수 없|없는 주법|미지원")
UNSURE = re.compile(r"확인되지 않|확인하지 못|확인할 수 없|미확인|모른다|알 수 없")  # 미확인이면 그렇다는 말이 문장에 있어야 한다
NOTE = re.compile(r"([A-G])([#♯b♭]?)(-?\d)\((\d+)\)")
SEMI = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
ID = re.compile(r"[A-Z]{3}-[A-Z]-\d+")
CODES = {
    "K00": "check 칸이 없거나 모양이 틀림", "K01": "근거 주장이 없음", "K02": "보류·반려된 근거", "K03": "조건부 근거의 조건이 빠짐",
    "K04": "악기나 프로필이 맞지 않음", "K05": "강제 규칙의 근거가 모자람", "K06": "음원의 제약을 악기의 제약으로 씀", "K07": "적는 음과 나는 음이 어긋남",
    "K08": "근거나 문장이 검토 뒤에 바뀜", "K09": "한 단체의 말에 단체 이름이 없음", "K10": "파생 구조의 예외가 빠짐", "K11": "수치가 근거와 다름", "K12": "미확인을 미지원으로 바꿈",
}


def sha(x) -> str:
    return hashlib.sha256(json.dumps(x, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


def claim_sha(c) -> str:
    return sha([c.get("statement"), c.get("verdict"), c.get("approved_value"), c.get("conditions"), c.get("capability"),
                [[e.get("source_id"), e.get("supports"), e.get("excerpt")] for e in c.get("evidence", [])]])


def rule_sha(r) -> str:
    return sha([r["rule"], r["enforcement"], r.get("ai_action"), r.get("note"), r["claims"], r.get("about"), r.get("setting")])


def numbers(s: str) -> list[float]:
    """음이름의 옥타브 숫자와 주장 ID, 4현 같은 이름을 뺀 수."""
    s = ID.sub(" ", s)
    s = re.sub(r"(?<![A-Za-z])[A-G][#♯b♭]?-?\d(?!\d)", " ", s)
    s = re.sub(r"\b[A-Z]+\d+\b|\d현|\d줄|MIDI \d+=C4", " ", s)
    return [float(x) for x in re.findall(r"\d+(?:\.\d+)?", s)]


def flat_numbers(o) -> set[float]:
    if isinstance(o, bool) or o is None:
        return set()
    if isinstance(o, (int, float)):
        return {float(o)}
    if isinstance(o, str):
        return set(numbers(o)) | {float(m) for *_, m in NOTE.findall(o)}
    if isinstance(o, dict):
        return set().union(*(flat_numbers(v) for v in o.values()), *(flat_numbers(k) for k in o)) if o else set()
    return set().union(*map(flat_numbers, o)) if o else set()


def at(o, path):
    for k in [p for p in str(path).split(".") if p]:
        o = o[int(k)] if isinstance(o, list) else o[k]
    return o


def derived(expr: str) -> float:
    if not re.fullmatch(r"[\d+\-*. ]+", expr):
        raise ValueError(expr)
    return float(eval(expr, {"__builtins__": {}}))  # noqa: S307 숫자와 + - * 만 받는다


def structure_of(c) -> str | None:
    return next((t for w, t in SCOPE_WORDS if w in (c.get("scope") or "")), None)


def direct_groups(c, S) -> set[str]:
    return {S[e["source_id"]]["origin_group"] for e in c.get("evidence", []) if e.get("supports") == "yes" and e.get("read", "full") == "full"
            and not e.get("family_scope") and e.get("source_id") in S and S[e["source_id"]]["kind"] not in ("tertiary", "vendor_library")}


def check_rules(rules: dict, data: dict, patch_claims: dict | None = None) -> dict:
    out, manual = [], []
    add = lambda code, r, msg: out.append({"code": code, "rule": r, "msg": msg})  # noqa: E731
    C = {c["id"]: c for c in data["claims"]} | {c["id"]: c for c in (patch_claims or {}).get("claims", [])}
    S = {s["source_id"]: s for s in data.get("sources", [])}
    variants = set(rules.get("structures", {}).get("derived", []))
    own = rules.get("structures", {}).get("own", "standard")
    allr = [(r, "instrument") for r in rules["rules"]] + [(r, "patch") for r in rules.get("patch_rules", {}).get("rules", [])]
    if rules.get("instrument") != data.get("instrument"):
        add("K04", "(파일)", f"규칙은 {rules.get('instrument')}, 주장은 {data.get('instrument')}")
    for r, part in allr:
        i, k = r["id"], r.get("check")
        if not isinstance(k, dict) or not {"structures", "exclusions", "pitch_domain", "evidence", "review"} <= set(k):
            add("K00", i, "check 칸이 없거나 structures, exclusions, pitch_domain, evidence, review 가운데 빠진 것이 있음")
            continue
        text, force = r["rule"], r["enforcement"] in ("hard", "conditional")
        have = [C[x] for x in r["claims"] if x in C]
        if not r["claims"]:
            add("K01", i, "근거가 하나도 없음")
        for x in r["claims"]:
            if x not in C:
                add("K01", i, f"없는 주장 {x}")
        inst = [c for c in have if c.get("layer") not in ("patch", "engine")]
        snd = [c for c in have if c.get("layer") in ("patch", "engine")]
        # 근거의 상태
        for c in inst + snd:
            v = c.get("verdict", "approved")
            if v in ("held", "rejected") and (force or r.get("nature") != "unconfirmed"):
                add("K02", i, f"{c['id']}은 {v}인데 규칙은 {r['enforcement']}, nature {r.get('nature')}")
            if r["enforcement"] == "hard":
                n = len(direct_groups(c, S))
                if v != "approved" or (c in inst and n < 2):
                    add("K05", i, f"{c['id']}: 판정 {v}, 이 악기를 직접 말하는 비백과 단체 {n}")
            if v == "conditional":
                for n, cond in enumerate(c.get("conditions", [])):
                    m = next((q for q in k.get("conditions", []) if q["claim"] == c["id"] and q["n"] == n), None)
                    if m and m.get("skip"):
                        manual.append({"rule": i, "why": f"{c['id']}의 조건 {n}을 옮기지 않은 까닭: {m['skip']}"})
                    elif not m:
                        add("K03", i, f"{c['id']}의 조건 {n}이 규칙에 적혀 있지 않음: {cond}")
                    elif not m["mark"] or m["mark"] not in text:
                        add("K03", i, f"{c['id']}의 조건 {n}을 나타내는 말 '{m['mark']}'이 규칙 문장에 없음")
        for m in k.get("marks", []):
            if m not in text:
                add("K03", i, f"규칙 문장에 있어야 할 말 '{m}'이 없음")
        # 대상
        want = set(k["structures"])
        if want & set(k["exclusions"]):
            add("K04", i, f"적용과 제외가 겹침: {sorted(want & set(k['exclusions']))}")
        if k.get("profiles") and rules["profile_id"] not in k["profiles"]:
            add("K04", i, f"{rules['profile_id']}이 적용 프로필에 없음")
        if "any" not in want and own not in want and not k.get("asks_for"):
            add("K04", i, f"이 파일의 구조는 {own}인데 규칙은 {sorted(want)}")
        for c in inst:
            s = structure_of(c)
            if s and s != "standard" and s not in want and "any" not in want:
                add("K04", i, f"{c['id']}은 {s}의 주장인데 규칙은 {sorted(want)}에 적용")
            if s == "standard" and c.get("profile_field") in STRUCTURAL and ("any" in want or want - {"standard"}) and force and not (k.get("asks_for")):
                add("K10", i, f"{c['id']}은 표준 구조의 값인데 {sorted(want)}에도 적용")
        if own == "standard" and (r.get("calculator") in ("range_low", "chord_ok") or r["enforcement"] == "hard") and any(c.get("profile_field") in STRUCTURAL for c in inst):
            miss = variants - set(k["exclusions"]) - want
            if miss:
                add("K10", i, f"표준 조율에 기댄 규칙인데 제외에 없는 구조: {sorted(miss)}")
        # 음원과 악기
        if snd and r.get("about") != "patch":
            add("K06", i, f"음원 주장 {[c['id'] for c in snd]}에 기대면서 about이 {r.get('about')}")
        if r.get("about") == "patch" and r["enforcement"] in ("hard", "conditional"):
            add("K06", i, f"음원의 이야기를 {r['enforcement']}로 둠")
        if part == "instrument" and r.get("about") == "patch" or part == "patch" and r.get("about") != "patch":
            add("K06", i, f"{part} 규칙 자리에 about {r.get('about')}")
        # 음과 수
        for L, acc, o, m in NOTE.findall(text):
            z = SEMI[L] + {"#": 1, "♯": 1, "b": -1, "♭": -1, "": 0}[acc] + (int(o) + 1) * 12
            if z != int(m):
                add("K07" if abs(z - int(m)) == 12 else "K11", i, f"{L}{acc}{o}({m})의 음이름은 {z}")
        dom, known = k["pitch_domain"], set()
        if dom not in ("sounding", "written", "none"):
            add("K07", i, f"pitch_domain {dom}")
        for v in k.get("values", []):
            try:
                src = C[v["claim"]] if v.get("claim") else None
                if "derived" in v:
                    ref, base = derived(v["derived"]), numbers(v["derived"])
                    if src is not None and not set(base[:1]) <= flat_numbers(src.get("approved_value")) | flat_numbers(src["statement"]):
                        add("K11", i, f"식 {v['derived']}의 {base[:1]}이 {v['claim']}에 없음")
                elif "path" in v:
                    ref = float(at(src["approved_value"], v["path"]))
                else:
                    ref = float(v["value"]) if float(v["value"]) in flat_numbers(src["statement"]) | flat_numbers(src.get("approved_value")) else None
            except (KeyError, IndexError, TypeError, ValueError) as e:
                add("K11", i, f"값 {v}의 근거를 읽지 못함: {type(e).__name__}")
                continue
            if v.get("pitch") and dom == "written" and ref is not None:
                ref += 12
            if ref is None or abs(ref - float(v["value"])) > v.get("tol", 0):
                d = None if ref is None else float(v["value"]) - ref
                add("K07" if v.get("pitch") and d is not None and abs(d) == 12 else "K11", i, f"규칙의 {v['value']}, 근거 {v.get('claim')}의 값 {ref}")
            else:
                known.add(float(v["value"]))
        for n in numbers(text) + [float(m) for *_, m in NOTE.findall(text)]:
            if n not in known and n not in k.get("plain_numbers", []):
                add("K11", i, f"문장의 수 {n:g}이 values에 없음")
        if dom == "none" and (NOTE.search(text) or any(v.get("pitch") for v in k.get("values", []))):
            add("K07", i, "음을 말하는 규칙인데 pitch_domain이 none")
        # 귀속
        att = {(a["claim"], a["group"]) for a in k.get("attribution", [])}
        said = text + " " + (r.get("note") or "")
        for c in inst:
            g = direct_groups(c, S)
            allg = {S[e["source_id"]]["origin_group"] for e in c.get("evidence", []) if e.get("supports") == "yes" and e.get("source_id") in S and S[e["source_id"]]["kind"] != "tertiary"}
            if len(allg) == 1 and (c["id"], next(iter(allg))) not in att:
                add("K09", i, f"{c['id']}은 비백과 단체 {next(iter(allg))}에만 기대는데 attribution에 없음")
            for a, ns in NAMES.items():
                if any(re.search(rf"{n}(?:은|는|이|가|만|의|도)", c["statement"]) for n in ns) and not any(n in said for n in ns) and (c["id"], a) not in {(w["claim"], w["group"]) for w in k.get("not_used", [])}:
                    add("K09", i, f"{c['id']}은 {ns[0]}의 말이라고 적는데 규칙과 덧붙임에 이름이 없음")
        # 검토 뒤의 변화
        ev, rv = k["evidence"], k["review"]
        if rv.get("state") not in ("reviewed", "needs_reread", "not_reviewed"):
            add("K08", i, f"review.state {rv.get('state')}")
        for c in have:
            e = ev.get(c["id"])
            if not e or e["sha"] != claim_sha(c):
                if rv.get("state") == "reviewed":
                    add("K08", i, f"{c['id']}이 검토 뒤에 바뀜" if e else f"{c['id']}의 검토한 때의 상태가 없음")
                else:
                    manual.append({"rule": i, "why": f"{c['id']}이 바뀜. 재검토 필요"})
        if rv.get("state") == "reviewed" and rv.get("rule_sha") != rule_sha(r):
            add("K08", i, "규칙 문장이 검토 뒤에 바뀜")
        if rv.get("state") != "reviewed":
            manual.append({"rule": i, "why": f"검토 상태 {rv.get('state')}. 승인이나 제품 후보로 쓰지 않는다"})
        # 지원 여부
        sup = k.get("support")
        for c in snd:
            cap = c.get("capability")
            if cap and not sup:
                add("K12", i, f"{c['id']}은 지원 여부({cap})를 말하는데 support가 없음")
        if sup:
            cap = C.get(sup["claim"], {}).get("capability", "unknown")
            if sup["says"] != cap or cap == "unknown" and (ABSENT.search(text) or not UNSURE.search(text)):
                add("K12", i, f"근거 {sup['claim']}은 {cap}, 규칙은 {sup['says']}: {text[:40]}")
        manual.append({"rule": i, "why": "문장의 뜻이 근거보다 넓은지, 예외와 '보통' 같은 말이 옮겨졌는지는 읽어서 본다"})
    return {"errors": out, "manual": manual, "rules": len(allr)}


def check_links(base: dict, link: dict, own: dict | None = None, structure: str = "extension") -> list[dict]:
    """파생 프로필이 물려받는 기본 규칙 가운데, 그 구조를 제외한다고 적힌 규칙이 덮이지 않고 남는지 본다."""
    over, drop, mine = link.get("rules_overridden", {}), set(link.get("rules_not_inherited", [])), {r["id"] for r in (own or {}).get("rules", [])}
    out = []
    for r in base["rules"]:
        if structure in r.get("check", {}).get("exclusions", []) and r["id"] not in over and r["id"] not in drop:
            out.append({"code": "K10", "rule": r["id"], "msg": f"{structure}에 적용하지 않는 규칙인데 파생 프로필이 그대로 물려받음"})
    for a, b in over.items():
        if own is not None and b not in mine:
            out.append({"code": "K10", "rule": a, "msg": f"덮는 규칙 {b}이 없음"})
    return out


def stamp(rules: dict, data: dict, patch_claims: dict | None = None):
    C = {c["id"]: c for c in data["claims"]} | {c["id"]: c for c in (patch_claims or {}).get("claims", [])}
    for r in rules["rules"] + rules.get("patch_rules", {}).get("rules", []):
        if "check" in r:
            r["check"]["evidence"] = {x: {"verdict": C[x].get("verdict"), "wording_rev": C[x].get("wording_rev"), "sha": claim_sha(C[x])} for x in r["claims"] if x in C}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rules", type=Path)
    ap.add_argument("claims", type=Path)
    ap.add_argument("--patch-claims", type=Path)
    ap.add_argument("--links", type=Path)
    ap.add_argument("--stamp", action="store_true")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    J = lambda p: json.loads(p.read_text(encoding="utf-8")) if p else None  # noqa: E731
    rules, data, pc = J(a.rules), J(a.claims), J(a.patch_claims)
    if a.stamp:
        stamp(rules, data, pc)
        a.rules.write_text(json.dumps(rules, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    r = check_rules(rules, data, pc)
    if a.links:
        for L in J(a.links)["instruments"].values():
            r["errors"] += check_links(rules, L)
    if a.out:
        a.out.write_text(json.dumps(r, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for e in r["errors"]:
        print(e["code"], e["rule"], e["msg"])
    print(f"규칙 {r['rules']}개, 오류 {len(r['errors'])}, 읽어서 볼 것 {len(r['manual'])}")
    sys.exit(bool(r["errors"]))


if __name__ == "__main__":
    main()
