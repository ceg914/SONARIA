#!/usr/bin/env python3
"""IKE 주장 데이터 자동 검사. 검사 코드는 docs/ike/IKE_VALIDATION_PROTOCOL.md 11장.

  python docs/ike/tools/ike_validate.py docs/ike/flute/claims.json --text-dir build/ike_cache/txt \
      --baseline 이전판.json --release docs/ike/flute/flute_release.json
  python docs/ike/tools/ike_validate.py 주장.json --list-review-targets

종료 코드: 0 통과, 1 오류 있음, 2 오류는 없지만 검증 불가 항목 있음(원문 캐시 없음). jsonschema 4.x가 필요하다.
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
SCHEMA_DIR = HERE.parent / "schema"
TIERS = {"transposition_semitones": "T1", "range_general_midi": "T1", "polyphony": "T1",
         "family": "T3", "notation": "T3", "name": "T3"}
PITCH_FIELDS = {"range_general_midi", "range_recommended_midi"}
LITERATURE = ("physical", "performance")
PREFIX = {"physical": "I", "performance": "I", "patch": "P", "engine": "E"}
NOTE_RE = re.compile(r"(?<![A-Za-z0-9])([A-Ga-g])([#♯b♭]?)(-?\d)(?![0-9A-Za-z])")
SEMI = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
WARN = {"J02", "Q03"}


def tier_for(layer: str, field: str) -> str:
    return "M" if layer in ("patch", "engine") else TIERS.get(field.split("[")[0], "T2")


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("\u00a0", " ")).strip()


@functools.lru_cache(maxsize=256)
def _read_text(path: str, mtime_ns: int) -> tuple[str, str]:
    t = norm(Path(path).read_text(encoding="utf-8", errors="replace"))
    return t, hashlib.sha256(t.encode()).hexdigest()


def note_midi(letter, acc, octave) -> int:
    return SEMI[letter.upper()] + {"#": 1, "♯": 1, "b": -1, "♭": -1, "": 0}[acc] + (int(octave) + 1) * 12


def groups(claim, sources):
    """직접 진술(yes)로 셀 수 있는 원천 그룹 → 비백과인가."""
    kind_of = {}
    for s in sources.values():
        kind_of.setdefault(s["origin_group"], s["kind"])
    out = {}
    for e in claim["evidence"]:
        s = sources.get(e["source_id"])
        if not s or e["read"] != "full" or e["supports"] != "yes" or e.get("excerpt_type") == "heading":
            continue
        g = e.get("origin_group") or s["origin_group"]
        kind = kind_of.get(g, s["kind"]) if e.get("origin_group") else s["kind"]
        if kind != "vendor_library":
            out[g] = out.get(g, False) or kind in ("primary", "secondary")
    return out


def meets_tier(claim, sources) -> tuple[bool, str]:
    t = claim["tier"]
    if t == "M":
        ok = any(e["supports"] == "yes" and e["read"] == "full" and sources.get(e["source_id"], {}).get("kind") == "repo_measurement"
                 for e in claim["evidence"])
        return ok, "측정 근거 있음" if ok else "측정 근거 없음"
    if any(not c["resolved"] for c in claim["conflicts"]):
        return False, "풀리지 않은 상충"
    g = groups(claim, sources)
    n, non = len(g), sum(g.values())
    if t == "T1":
        b = claim["review"].get("blind", {})
        blind = b.get("match") in ("same", "different") and b.get("independence", "full") == "full"
        return non >= 2 and blind, f"비백과 {non}/2, 블라인드 {'있음' if blind else '없음'}"
    if t == "T2":
        return n >= 2 and non >= 1, f"그룹 {n}/2, 비백과 {non}/1"
    return (non >= 1 or n >= 2) and bool(claim.get("counter_search")), f"비백과 {non}/1, 반증 탐색 {'있음' if claim.get('counter_search') else '없음'}"


def walk(o):
    if isinstance(o, dict):
        yield o
        for v in o.values():
            yield from walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from walk(v)


def shingles(s, n=8):
    w = re.findall(r"[\w'’♯♭#]+", s.lower())
    return {tuple(w[i:i + n]) for i in range(len(w) - n + 1)}


def midi_values(claim):
    v = claim.get("approved_value")
    if isinstance(v, dict):
        if isinstance(v.get("midi"), int):
            return [v["midi"]]
        if isinstance(v.get("midi_range"), list):
            return list(v["midi_range"])
    return [v] if isinstance(v, int) and not isinstance(v, bool) else []


def validate(data, *, text_dir=None, baseline=None, release=None, repo=REPO, schema=True):
    F = []

    def add(code, where, msg):
        F.append({"code": code, "severity": "unverifiable" if code == "Q02" else "warning" if code in WARN else "error", "where": where, "message": msg})

    if schema:
        import jsonschema
        v = jsonschema.Draft202012Validator(json.loads((SCHEMA_DIR / "ike_claims_v2.schema.json").read_text(encoding="utf-8")))
        errs = sorted(v.iter_errors(data), key=lambda e: list(map(str, e.path)))
        for e in errs[:50]:
            add("S01", "/".join(map(str, e.path)) or "(root)", e.message[:200])
        if errs:  # 형태가 깨지면 관계 검사는 의미가 없다
            return F
    claims, sources = data["claims"], {}
    for s in data["sources"]:
        if s["source_id"] in sources:
            add("I05", s["source_id"], "출처 ID 중복")
        sources[s["source_id"]] = s
    C = {}
    for c in claims:
        if c["id"] in C:
            add("I01", c["id"], "주장 ID 중복")
        C[c["id"]] = c

    texts = {}
    for sid, s in sources.items():
        if s["kind"] == "repo_measurement" or "cache_stem" not in s:
            continue
        p = Path(text_dir) / f"{s['cache_stem']}.txt" if text_dir else None
        if p and p.is_file():
            texts[sid], digest = _read_text(str(p), p.stat().st_mtime_ns)
            if s.get("text_sha256") and digest != s["text_sha256"]:
                add("Q03", sid, "본문이 기록할 때와 다르다. 인용문 대조 결과로 판단할 것")

    for c in claims:
        i, lit = c["id"], c["layer"] in LITERATURE
        if c["id"].split("-")[1] != PREFIX[c["layer"]]:
            add("I02", i, f"{c['layer']} 계층의 접두는 {PREFIX[c['layer']]}")
        for r in c["premises"] + ([c["split_from"]] if "split_from" in c else []):
            if r not in C:
                add("I03", i, f"없는 주장 {r}")
        for k, e in enumerate(c["evidence"]):
            s = sources.get(e["source_id"])
            if not s:
                add("I04", i, f"없는 출처 {e['source_id']}")
                continue
            if s["kind"] == "repo_measurement":
                if not (s.get("file_sha256") and e.get("method") and e.get("script")):
                    add("F05", i, f"근거 {k}: 파일 해시·방법·스크립트 중 빠진 것이 있음")
                elif not (Path(repo) / e["script"]).is_file():
                    add("F05", i, f"근거 {k}: 스크립트 {e['script']}가 저장소에 없음")
                continue
            if e["read"] != "full":
                continue
            x = e.get("excerpt")
            if not x:
                add("Q01", i, f"근거 {k}: 인용문이 없음")
                continue
            if e["source_id"] in texts:
                if norm(x) not in texts[e["source_id"]]:
                    add("Q01", i, f"근거 {k}: 본문에 없는 인용문 {x[:50]!r}")
            else:
                add("Q02", i, f"근거 {k}: 본문 캐시 없음({s.get('cache_stem', e['source_id'])})")
            if e["supports"] == "yes":
                title = norm(s["title"]).lower()
                if e.get("excerpt_type") == "heading" or norm(x).lower() in title or (len(x.split()) < 4 and not re.search(r"\d", x)):
                    add("Q04", i, f"근거 {k}: 제목·이름뿐인 인용문을 직접 진술로 셈")
            if c["profile_field"].split("[")[0] in PITCH_FIELDS and e["supports"] in ("yes", "partial") and NOTE_RE.search(x) and not e.get("pitch_convention"):
                add("F04", i, f"근거 {k}: 옥타브 표기 없음")
        ys = [(e.get("origin_group") or sources[e["source_id"]]["origin_group"], e.get("excerpt", "")) for e in c["evidence"]
              if e["supports"] == "yes" and e["source_id"] in sources and e.get("excerpt")]
        for a in range(len(ys)):
            for b in range(a + 1, len(ys)):
                if ys[a][0] != ys[b][0] and shingles(ys[a][1]) & shingles(ys[b][1]):
                    add("Q05", i, f"{ys[a][0]}와 {ys[b][0]}의 인용문이 8단어 이상 같음")

        if not c["scope"].strip():
            add("F01", i, "적용 범위가 비어 있음")
        rel = c["verdict"] in ("approved", "conditional")
        if c["verdict"] == "conditional" and not c["conditions"]:
            add("F02", i, "조건부인데 조건이 없음")
        if c["verdict"] == "held" and (not c.get("hold_reason") or c["approved_value"] is not None):
            add("F03", i, "보류인데 사유가 없거나 승인 값이 남아 있음")
        if rel and c["approved_value"] is None:
            add("F08", i, "승인·조건부인데 값이 없음")
        if c["layer"] == "engine" and not c.get("engine"):
            add("F07", i, "엔진 이름·버전이 없음")
        for d in walk([c["approved_value"]]):
            m = NOTE_RE.fullmatch(str(d.get("note", "")))
            if isinstance(d.get("midi"), int) and m and note_midi(*m.groups()) != d["midi"]:
                add("F06", i, f"{d['note']} ≠ MIDI {d['midi']}")
        for m in re.finditer(r"([A-G])([#♯b♭]?)(-?\d)\((?:MIDI )?(\d{2,3})\)", c["statement"] + " " + c["scope"] + " " + " ".join(c["conditions"])):
            if note_midi(m[1], m[2], m[3]) != int(m[4]):
                add("F06", i, f"본문의 {m[0]}")

        if c["tier"] != tier_for(c["layer"], c["profile_field"]):
            add("J09", i, f"등급 {c['tier']}, 표는 {tier_for(c['layer'], c['profile_field'])}")
        ok, why = meets_tier(c, sources)
        if rel and not ok:
            add("J01", i, f"{c['tier']} 기준 미달인데 {c['verdict']}: {why}")
        if c["verdict"] == "held" and ok and c.get("hold_reason") in ("insufficient_sources", "tertiary_only") and c["claim_type"] == "fact":
            add("J02", i, f"기준을 채우는데 근거 부족으로 보류: {why}")
        if rel and c["basis"] == "inference":
            add("J08", i, "문헌 추론만으로 승인")
        if c["basis"] == "derived" and not c.get("derivation"):
            add("F05", i, "계산한 값인데 식이 없음")
        h = c["history"]
        prev = None
        for n, ev in enumerate(h):
            if n and ev["from"] != prev:
                add("J03", i, f"이력 {n}: from={ev['from']}, 앞 이벤트의 to={prev}")
            prev = ev["to"]
        if prev != c["verdict"]:
            add("J03", i, f"마지막 이력 {prev} ≠ 현재 {c['verdict']}")
        if sum(ev.get("type") == "restated" for ev in h) != c["wording_rev"] - 1:
            add("J06", i, f"wording_rev={c['wording_rev']}인데 restated 이력 {sum(ev.get('type') == 'restated' for ev in h)}건")
        rv = c["review"]
        if rel and not (rv["wording_rev"] == c["wording_rev"] and (rv["state"] == "reviewed" or (rv["state"] == "script" and c["tier"] == "M"))):
            add("J07", i, f"현재 문장(rev {c['wording_rev']})이 검토되지 않음: {rv['state']} rev {rv['wording_rev']}")

    # 이전 판과 비교
    if baseline:
        for b in baseline["claims"]:
            c = C.get(b["id"])
            if not c:
                add("J05", b["id"], "이전 판에 있던 주장이 없음")
                continue
            if c["history"][:len(b["history"])] != b["history"]:
                add("J04", b["id"], "이전 이력이 지워지거나 바뀜")
            tail = c["history"][len(b["history"]):]
            if c["statement"] != b["statement"] and not any(ev.get("type") == "restated" and ev.get("previous_statement") == b["statement"] for ev in tail):
                add("J06", b["id"], "문장이 바뀌었는데 이전 문장을 담은 restated 이력이 없음")

    # 연결표
    M = data["capability_matrix"]
    listed = {r["instrument_claim"] for r in M}
    for c in claims:
        if c["layer"] == "performance" and c["profile_field"] == "techniques" and c["claim_type"] == "fact" and c.get("technique") and c["id"] not in listed:
            add("X05", c["id"], f"연주법 {c['technique']}이 연결표에 없음")
    for r in M:
        w = f"연결표:{r['technique']}"
        refs = {k: r[k] for k in ("instrument_claim", "patch_claim", "engine_claim")}
        for k, v in refs.items():
            if v and v not in C:
                add("I03", w, f"없는 주장 {v}")
        ic, pc, ec = (C.get(refs[k]) for k in refs)
        iok = bool(ic and ic["verdict"] in ("approved", "conditional"))
        pcap = pc.get("capability", "unknown") if pc and pc["verdict"] in ("approved", "conditional") else "unknown"
        # 엔진 주장: present = 시험을 통과해 확인됨, partial/absent = 소리는 나도 렌더 시험에 FAIL이 있음(음원 기준 3장)
        ecap = ec.get("capability") if ec and ec["verdict"] in ("approved", "conditional") else None
        eok, want_e = ecap == "present", {"present": "verified", "partial": "failed", "absent": "failed"}.get(ecap)
        if (r["instrument"] == "yes") != iok:
            add("X01", w, f"악기 표시 {r['instrument']}, 주장 판정 {ic['verdict'] if ic else '없음'}")
        elif r["usable"] is True and not iok:
            add("X01", w, "악기 쪽이 확인되지 않았는데 usable")
        if r["patch"] != pcap:
            add("X02", w, f"패치 표시 {r['patch']}, 주장은 {pcap}")
        elif r["usable"] is True and pcap not in ("present", "partial"):
            add("X02", w, "패치에 없는데 usable")
        if (want_e and r["engine"] != want_e) or (not want_e and r["engine"] in ("verified", "failed")) or (r["usable"] is True and not eok):
            add("X03", w, f"엔진 표시 {r['engine']}, usable {r['usable']}, 엔진 주장 {ecap}")

    # 음역
    lows = [(m, c) for c in claims if c["profile_field"] == "range_general_midi[0]" and c["verdict"] in ("approved", "conditional") for m in midi_values(c)]
    highs = [(m, c) for c in claims if c["profile_field"] == "range_general_midi[1]" and c["verdict"] in ("approved", "conditional") for m in midi_values(c)]
    if lows and highs and max(m for m, _ in lows) >= min(m for m, _ in highs):
        add("X06", "range_general_midi", "하한이 상한보다 높음")
    for vals, side, name in ((lows, min, "하한"), (highs, max, "상한")):
        std = [m for m, c in vals if c["verdict"] == "approved"]
        ext = [m for m, c in vals if c["verdict"] == "conditional"]
        if std and ext and side(std + ext) in std and side(std + ext) not in ext:
            add("X06", "range_general_midi", f"표준 {name}이 확장 {name}보다 넓음")
    for c in claims:
        v = c.get("approved_value")
        if c["layer"] != "patch" or c["verdict"] not in ("approved", "conditional") or not isinstance(v, dict):
            continue
        if "union" in v and lows and highs:
            lo, hi = min(m for m, _ in lows), max(m for m, _ in highs)
            if (v["union"][0] < lo or v["union"][1] > hi) and not v.get("beyond_instrument_note"):
                add("X04", c["id"], f"패치 {v['union']}가 악기 음역 {[lo, hi]}를 벗어남")
        if "keyswitch_midi" in v and "playing_midi" in v:
            (a, b), (p, q) = v["keyswitch_midi"], v["playing_midi"]
            if a <= q and p <= b:
                add("X07", c["id"], "키스위치 건반이 연주 건반과 겹침")

    # 동결 파일과 배포 데이터
    for f, h in data["baseline"]["frozen_files"].items():
        p = Path(repo) / f
        if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest() != h:
            add("R03", f, "동결한 산출물이 없거나 바뀜")
    if release is not None:
        import ike_release
        want = ike_release.build(data, release.get("generated_from", {}))
        for layer in want["layers"]:
            got = {e["claim_id"]: e for e in release.get("layers", {}).get(layer, [])}
            for e in want["layers"][layer]:
                if got.pop(e["claim_id"], None) != e:
                    add("R01", e["claim_id"], "배포 데이터가 주장 데이터와 다르거나 빠짐")
            for cid in got:
                c = C.get(cid)
                add("R02" if c and c["verdict"] not in ("approved", "conditional") or c and any(f["code"] == "J07" and f["where"] == cid for f in F) else "R01", cid, "배포하면 안 되는 주장이 들어 있음")
        if release.get("capability_matrix") != want["capability_matrix"]:
            add("R01", "capability_matrix", "연결표가 다름")
    return F


def review_targets(data):
    """비교 검토 대상(프로토콜 7장)."""
    prem = {p for c in data["claims"] for p in c["premises"]}
    out = {}
    for c in data["claims"]:
        if c["layer"] not in LITERATURE or c["claim_type"] == "design":
            continue
        why = [n for n, t in (("보류", c["verdict"] == "held"), ("현재 문장 미검토", c["review"]["wording_rev"] != c["wording_rev"] or c["review"]["state"] == "unreviewed"),
                              ("다른 주장의 전제", c["id"] in prem), ("상충", any(not x["resolved"] for x in c["conflicts"]))) if t]
        if why:
            out[c["id"]] = why
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("claims", type=Path)
    ap.add_argument("--text-dir", type=Path)
    ap.add_argument("--baseline", type=Path)
    ap.add_argument("--release", type=Path)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--list-review-targets", action="store_true")
    a = ap.parse_args()
    load = lambda p: json.loads(p.read_text(encoding="utf-8")) if p else None  # noqa: E731
    data = load(a.claims)
    if a.list_review_targets:
        for k, v in review_targets(data).items():
            print(k, ", ".join(v))
        return 0
    f = validate(data, text_dir=a.text_dir, baseline=load(a.baseline), release=load(a.release))
    n = {s: sum(x["severity"] == s for x in f) for s in ("error", "warning", "unverifiable")}
    if a.json:
        a.json.write_text(json.dumps({"file": a.claims.name, "sha256": hashlib.sha256(a.claims.read_bytes()).hexdigest(), "counts": n, "findings": f}, ensure_ascii=False, indent=1), encoding="utf-8")
    for x in f:
        print(f"{x['severity']:12} {x['code']} {x['where']}: {x['message']}")
    print(f"오류 {n['error']}, 경고 {n['warning']}, 검증 불가 {n['unverifiable']}")
    return 1 if n["error"] else 2 if n["unverifiable"] else 0


if __name__ == "__main__":
    sys.path.insert(0, str(HERE))
    sys.exit(main())
