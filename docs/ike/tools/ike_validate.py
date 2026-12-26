#!/usr/bin/env python3
"""IKE 주장 데이터 자동 검사. 검사 코드는 docs/ike/IKE_VALIDATION_PROTOCOL.md 11장.

  python docs/ike/tools/ike_validate.py docs/ike/flute/claims.json --text-dir build/ike_cache/txt \
      --baseline 이전판.json --release docs/ike/flute/flute_release.json
  python docs/ike/tools/ike_validate.py 주장.json --list-review-targets

종료 코드: 0 통과, 1 오류 있음, 2 오류는 없지만 검증 불가 항목 있음(원문 캐시 없음, 배포 대상에 확인하지 않은 수동 항목).
수동 확인 목록(M01~M04)의 판단은 주장 데이터 옆 manual_checks.json에 적는다. jsonschema 4.x가 필요하다.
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
sys.path.insert(0, str(HERE))
import ike_release  # noqa: E402
import ike_templates  # noqa: E402

REPO = HERE.parents[2]
TEMPLATE = "docs/ike/tools/ike_templates.py"
SCHEMA_DIR = HERE.parent / "schema"
TIERS = {"transposition_semitones": "T1", "range_general_midi": "T1", "polyphony": "T1",
         "family": "T3", "notation": "T3", "name": "T3"}
PITCH_FIELDS = {"range_general_midi", "range_recommended_midi"}
LITERATURE = ("physical", "performance")
PREFIX = {"physical": "I", "performance": "I", "patch": "P", "engine": "E"}
NOTE_RE = re.compile(r"(?<![A-Za-z0-9])([A-Ga-g])([#♯b♭]?)(-?\d)(?![0-9A-Za-z])")
SEMI = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
WARN = {"J02", "Q03"}
UNVERIFIABLE = {"Q02", "M01", "M02", "M03", "M04"}
MIDDLE_C_RE = re.compile(r"C(\d)\s*=\s*(?:middle C|가운데 도)|(?:middle C|가운데 도)\s*=\s*C(\d)", re.I)
# 비교·최상·전칭 표현. '하지만', '다만' 같은 말의 '만'은 뺀다
WIDE_RE = re.compile(r"가장|제일|보다|모든|모두|항상|언제나|반드시|유일|전부|뿐|(?<![지다])(?<=[가-힣)])만(?=[ .,]|$)")
# 엔진 주장 필드 → 렌더 시험
ENGINE_TEST = {"sounding_keys": "PE-01", "pitch": "PE-02", "keyswitch": "PE-03", "velocity": "PE-04", "onset_latency": "PE-05", "max_sustain": "PE-07",
               "repetition": "PE-08", "level_uniformity": "PE-09", "engine_difference": "PE-12", "polyphony": "PE-13", "envelope": "PE-06", "render_quality": "PE-10", "cleanup": "PE-11"}


TIERS_V4 = {**TIERS, "open_strings": "T1", "structure": "T3", "technique_basics": "T3"}  # 프로토콜 4판 3-1


def tier_for(layer: str, field: str, criteria: str = "v3") -> str:
    if criteria == "v4":
        return "M" if layer in ("patch", "engine") else TIERS_V4.get(re.split(r"[\[.]", field)[0], "T2")
    return "M" if layer in ("patch", "engine") else TIERS.get(field.split("[")[0], "T2")


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("\u00a0", " ")).strip()


@functools.lru_cache(maxsize=256)
def _read_text(path: str, mtime_ns: int) -> tuple[str, str]:
    t = norm(Path(path).read_text(encoding="utf-8", errors="replace"))
    return t, hashlib.sha256(t.encode()).hexdigest()


def note_midi(letter, acc, octave) -> int:
    return SEMI[letter.upper()] + {"#": 1, "♯": 1, "b": -1, "♭": -1, "": 0}[acc] + (int(octave) + 1) * 12


def excerpt_midis(e, transposition: int = 0) -> list[int] | None:
    """인용문의 음이름을 나는 음의 MIDI 번호로. 음이름이 없거나 옥타브 표기를 모르면 None(사람이 봐야 한다).

    transposition: 이조 악기의 (나는 음 − 적는 음). 표기 칸이 적는 음이라고만 밝힌 인용문에 더한다.
    """
    conv = e.get("pitch_convention", "")
    m = MIDDLE_C_RE.search(conv)
    if not m and "scientific" not in conv.lower():
        return None
    shift = 12 * (4 - int(m[1] or m[2])) if m else 0
    if "적는 음" in conv and "나는 음" not in conv:
        shift += transposition
    text = e.get("excerpt", "").translate({0x2080 + d: str(d) for d in range(10)})  # 아래 첨자 숫자(B♭₆)
    if "적는 음" in conv and "나는 음" in conv:  # "D3 (written E3)"처럼 둘을 함께 적은 문장: 적는 음은 세지 않는다
        text = re.sub(r"\bwritten (?=[A-Ga-g][#♯b♭]?-?\d)\S+", "", text)
    return [note_midi(*n.groups()) + shift for n in NOTE_RE.finditer(text)] or None


def site(url: str) -> str:
    """등록 도메인 근사값: 끝의 두 칸(edu.au처럼 두 칸짜리 국가 도메인이면 세 칸)."""
    host = re.sub(r"^[a-z]+://", "", url.lower()).split("/")[0].split(":")[0].split(".")
    return ".".join(host[-3:] if len(host) > 2 and len(host[-1]) == 2 and len(host[-2]) <= 3 else host[-2:])


def spans(xs) -> list:
    """[[60, 96]]처럼 구간 목록의 양 끝."""
    return [min(a for a, _ in xs), max(b for _, b in xs)] if xs else []


def leaf_floats(o):
    if isinstance(o, dict):
        for v in o.values():
            yield from leaf_floats(v)
    elif isinstance(o, list):
        for v in o:
            yield from leaf_floats(v)
    elif isinstance(o, float):
        yield round(o, 3)


def ms_as_seconds(o, ms=False):
    """이름에 ms가 든 칸의 숫자를 초로 바꾼 값. 측정은 밀리초로 남기고 문장은 초로 쓰는 일이 많다."""
    if isinstance(o, dict):
        for k, v in o.items():
            yield from ms_as_seconds(v, ms or "ms" in str(k).split("_"))
    elif isinstance(o, list):
        for v in o:
            yield from ms_as_seconds(v, ms)
    elif ms and isinstance(o, float):
        yield o / 1000


def script_hashes(script: Path, repo: Path) -> set[str]:
    """지금 파일과, 도구를 고치면서 archive/에 보관한 이전 판(이름_v3.py 등)의 해시."""
    return {hashlib.sha256(p.read_bytes()).hexdigest() for p in (script, *(repo / "docs/ike/archive").glob(f"{script.stem}_v*.py"))}


def template_mismatch(c, m) -> list[str]:
    """틀로 찍은 주장은 측정 파일에서 다시 찍어 글자까지 같은지 본다. 손으로 고친 문장은 걸린다."""
    got = ike_templates.one(m, c["profile_field"])
    if got is None:
        return [f"{c['profile_field']}을 측정 파일에서 찍을 수 없음"]
    _, statement, value, cap = got
    return [f"{k}이 측정 파일에서 찍은 것과 다름" for k, a, b in (("문장", c["statement"], statement), ("값", c["approved_value"], json.loads(json.dumps(value))), ("능력", c.get("capability"), cap)) if a != b]


def measured_mismatch(c, m) -> list[str]:
    """측정 주장이 측정 파일과 다른 점(X08). 비교할 줄 모르는 필드는 그렇다고 말한다."""
    bad, name, v = [], c["profile_field"].split(".", 1)[-1], c["approved_value"]
    val = v if isinstance(v, dict) else {}
    cap = c.get("capability")

    def want(what, claimed, measured):
        if claimed != measured:
            bad.append(f"{what}: 주장 {claimed}, 측정 {measured}")

    def want_cap(allowed, why):
        if cap is not None and cap not in allowed:
            bad.append(f"능력 {cap}, 측정으로는 {'·'.join(allowed)}({why})")

    if c["layer"] == "patch":
        f = m.get("file_checks", {})
        arts = m.get("articulations", [])
        named = f.get("PF-08", {}).get("techniques_named", {})
        if name == "key_range":
            want("음역", val.get("union"), spans(f["PF-02"]["union"]))
            want("키스위치별 음역", sorted(val.get("per_keyswitch", {}).values()) if "per_keyswitch" in val else None, sorted(spans(a["key_spans"]) for a in arts) if "per_keyswitch" in val else None)
        elif name.startswith("keyswitch"):
            want("키스위치 건반", val.get("keyswitch_midi"), spans(f["PF-03"]["keyswitch_zone"]))
            want("연주 건반", val.get("playing_midi"), spans(f["PF-02"]["union"]))
        elif name == "sustain_loop":
            loops = f["PF-06"].get("loops", bool(f["PF-06"]["loop_opcodes"] or f["PF-06"]["wav_with_smpl_loop"]))
            want("루프", val.get("loops"), loops)
            want_cap(("present",) if loops else ("absent",), "PF-06")
        elif name == "articulations":
            want("키스위치 이름", sorted(val.values()), sorted(a["label"] for a in arts))
        elif name == "velocity_layers":
            want("속도층", val.get("layers"), [{"keys": x["key_spans"], "layers": x["layers"]} for a in arts for x in a["velocity_layers"]])
        elif name == "variation":
            varied = any(a["random_ranges"] or a["round_robin"] for a in arts)
            want("변주", val.get("variation"), varied)
            want_cap(("present",) if varied else ("absent",), "PF-05")
        elif name == "sample_map":
            want("녹음한 음", val.get("sample_roots"), sorted({r for a in arts for r in a["sample_roots"]}))
            want("최대 이동 폭", val.get("max_shift_semitones"), max(a["max_shift_semitones"] for a in arts))
        elif name == "techniques_named":
            found = sorted(k for k, x in named.items() if x)
            want("이름이 있는 연주법", val.get("techniques_named"), found)
            want_cap(("present", "partial") if found else ("absent", "unknown"), "PF-08")
        elif name in named or name == "sustain_velocity":
            if name in named:
                want_cap(("present", "partial") if named[name] else ("absent", "unknown"), "PF-08")
            if "velocity_layers" in val and val["velocity_layers"] not in [[{"keys": x["key_spans"], "layers": x["layers"]} for x in a["velocity_layers"]] for a in arts]:
                bad.append("속도층이 어느 키스위치와도 맞지 않음(PF-04)")
        else:
            bad.append(f"{c['profile_field']}을 측정 파일과 비교하는 방법이 없음")
        return bad
    tests = m.get("render_checks", {})
    if name.startswith("offline_dropout") and "engines" in m and m.get("schema") == "ike.export_matrix.v1":
        cases = [x for p in m["engines"].get(val.get("engine_label"), {}).get("patches", {}).values() for x in p["cases"].values()]
        n = sum(x["different_from_truth"] for x in cases)
        want("시험 결과", val.get("result"), None if not cases else "FAIL" if n else "PASS")
        want("다른 파일", val.get("different"), n)
        want("내보낸 횟수", val.get("exports"), sum(x["exports"] for x in cases))
        want_cap(("partial", "absent") if n else ("present",), f"다른 파일 {n}개")
    elif name == "offline_dropout" and "runs" in m:
        n = sum(r.get("different", 0) for run in m["runs"].values() for r in (run.get("idle"), run.get("loaded")) if r)
        want("시험 결과", val.get("result"), "FAIL" if n else "PASS")
        want_cap(("partial", "absent") if n else ("present",), f"다른 렌더 {n}개")
    elif name in ENGINE_TEST and ENGINE_TEST[name] in tests:
        t = tests[ENGINE_TEST[name]]
        want("시험 결과", val.get("result"), t["result"])
        want_cap({"PASS": ("present",), "FAIL": ("partial", "absent")}.get(t["result"], ("present", "partial")), ENGINE_TEST[name])
    elif "results" in val:  # 연주법 하나를 키스위치별 결과로 말하는 주장
        by_name = {(a["label"] or "").split(" ")[0]: str(a["keyswitch"]) for a in m.get("articulations", [])}
        nested = all(isinstance(x, dict) for x in val["results"].values())
        cands = [by_name[k] for k in val["results"] if k in by_name] if nested else list(by_name.values())
        got = {ks: {pe: tests.get(pe, {}).get("by_keyswitch", {}).get(ks, {}).get("result") for pe in (val["results"][lab] if nested else val["results"])}
               for lab, ks in by_name.items() if ks in cands and (not nested or lab in val["results"])}
        label = {str(a["keyswitch"]): (a["label"] or "").lower() for a in m.get("articulations", [])}
        if nested:
            for lab, res in val["results"].items():
                want(f"{lab} 결과", res, got.get(by_name.get(lab)))
        else:
            mine = [r for ks, r in got.items() if name.split("_")[0] in label[ks]]
            if val["results"] not in mine:
                bad.append(f"결과: 주장 {val['results']}, 측정 {mine}")
        flat = [r for res in got.values() for r in res.values()] if nested else list(val["results"].values())
        want_cap(("partial", "absent") if "FAIL" in flat else ("present", "partial"), "키스위치별 결과")
    else:
        bad.append(f"{c['profile_field']}을 측정 파일과 비교하는 방법이 없음")
    lost = sorted(set(leaf_floats(v)) - set(leaf_floats(m)))
    if lost:
        bad.append(f"측정 파일에 없는 숫자 {lost[:5]}")
    # 문장과 설명글 속의 소수. 값이 많은 per_key까지 뒤지면 우연히 맞으므로 그 시험의 결과 안에서만 찾는다
    section = tests.get(ENGINE_TEST.get(name)) or {k: x for k, x in m.items() if k != "per_key"}
    known = [abs(x) for x in (*leaf_floats(section), *ms_as_seconds(section))]
    lost = [t for t in text_decimals([c["statement"], v]) if not any(abs(x - float(t)) <= 0.5 * 10 ** -len(t.split(".")[1]) + 1e-9 for x in known)]
    if lost:
        bad.append(f"글 속의 숫자 {lost[:5]}이 측정 결과에 없음")
    return bad


def text_decimals(x) -> list[str]:
    """글 속의 소수(판 번호 1.2.3, SHA 같은 것은 빼고)."""
    if isinstance(x, str):
        return re.findall(r"(?<![\d.\w])\d+\.\d+(?![\d.])", x)
    return [t for y in (x.values() if isinstance(x, dict) else x if isinstance(x, list) else ()) for t in text_decimals(y)]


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


def direct_nonenc(claim, sources) -> int:
    """이 악기를 직접 말하는 비백과 단체의 수(4판). 악기군 자료는 빼고 센다."""
    return sum(groups({"evidence": [e for e in claim["evidence"] if "family_scope" not in e]}, sources).values())


def counter_ok(claim) -> bool:
    return all(w in (claim.get("counter_search") or "") for w in ("찾은 말:", "범위:", "결과:"))


def meets_tier(claim, sources, criteria: str = "v3") -> tuple[bool, str]:
    t = claim["tier"]
    if t == "M":
        ok = any(e["supports"] == "yes" and e["read"] == "full" and sources.get(e["source_id"], {}).get("kind") == "repo_measurement"
                 for e in claim["evidence"])
        return ok, "측정 근거 있음" if ok else "측정 근거 없음"
    if any(not c["resolved"] for c in claim["conflicts"]):
        return False, "풀리지 않은 상충"
    g = groups(claim, sources)
    n, non = len(g), sum(g.values())
    if criteria == "v4":
        d = direct_nonenc(claim, sources)
        if t != "T1" and claim.get("nature") == "limit" and d < 2:
            return False, f"한계인데 이 악기를 직접 말하는 비백과 {d}/2"
        if t == "T1":
            non = d
        elif t == "T2" and n >= 2 and non >= 1 and not groups({"evidence": [e for e in claim["evidence"] if "family_scope" not in e]}, sources):
            return claim["verdict"] != "approved", "악기군 자료뿐이라 조건부까지만"
        elif t == "T3":
            return d >= 1 and counter_ok(claim), f"이 악기를 직접 말하는 비백과 {d}/1, 반대 탐색 {'있음' if counter_ok(claim) else '없음'}"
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


def validate(data, *, text_dir=None, baseline=None, release=None, repo=REPO, schema=True, manual=None, rules=None, patch_claims=None):
    """manual: manual_checks.json의 checks. M 코드는 배포 대상 주장에 확인하지 않은 항목이 있을 때만 나온다."""
    F = []

    def add(code, where, msg):
        F.append({"code": code, "severity": "unverifiable" if code in UNVERIFIABLE else "warning" if code in WARN else "error", "where": where, "message": msg})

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
        if c["tier"] == "T1" and not c["review"].get("blind"):
            add("Q06", i, f"핵심 필드 {c['profile_field']}인데 블라인드 질문이 없음")
        if rel and not lit and c["approved_value"] is not None:
            files = [e["measured_in"] for e in c["evidence"] if e.get("measured_in")]
            if not files:
                add("X08", i, "측정 파일(measured_in)을 적지 않아 비교할 수 없음")
            for e in c["evidence"]:  # 근거에 적은 스크립트가 그 측정을 만든 바로 그 파일인가
                p, q = Path(repo) / e.get("measured_in", ""), Path(repo) / e.get("script", "")
                made = json.loads(p.read_text(encoding="utf-8")).get("script_sha256") if p.is_file() else None
                # 보관한 이전 판으로 만든 측정은 이 데이터가 기준선에 고정해 둔 파일일 때만 받는다
                frozen = e.get("measured_in") in data["baseline"]["frozen_files"]
                if made and q.is_file() and made not in (script_hashes(q, Path(repo)) if frozen else {hashlib.sha256(q.read_bytes()).hexdigest()}):
                    add("X08", i, f"{e['script']}은 {e['measured_in']}을 만든 스크립트와 해시가 다르고, " + ("보관한 이전 판에도 없음" if frozen else "기준선에 고정한 측정도 아님"))
            for f in files:
                p = Path(repo) / f
                m = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None
                for msg in [f"{f}이 없음"] if m is None else template_mismatch(c, m) if c["review"].get("ref") == TEMPLATE else measured_mismatch(c, m):
                    add("X08", i, msg)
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

        cv = data["criteria_version"]
        if c["tier"] != tier_for(c["layer"], c["profile_field"], cv):
            add("J09", i, f"등급 {c['tier']}, 표는 {tier_for(c['layer'], c['profile_field'], cv)}")
        ok, why = meets_tier(c, sources, cv)
        if cv == "v4" and lit:
            if not c.get("nature"):
                add("J10", i, "nature가 없음")
            for k, e in enumerate(c["evidence"]):
                if "family_scope" not in e:
                    continue
                if e["supports"] == "yes" and (c["tier"] == "T1" or c.get("nature") == "limit" or c["profile_field"].split("[")[0] in PITCH_FIELDS):
                    add("J10", i, f"근거 {k}: 핵심·한계·음높이에 악기군 자료를 직접 진술로 셈")
                if e["source_id"] in texts and norm(e["family_scope"]["includes"]) not in texts[e["source_id"]]:
                    add("J10", i, f"근거 {k}: 이 악기가 든다는 인용문이 본문에 없음")
            if c["tier"] == "T3" and rel and not counter_ok(c):
                add("J11", i, "반대 탐색 기록에 찾은 말·범위·결과가 다 있지 않음")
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
        if rel and not ike_release.wording_reviewed(c):
            add("J07", i, f"현재 문장(rev {c['wording_rev']})이 검토되지 않음: {rv['state']} rev {rv['wording_rev']}")

    if data["criteria_version"] == "v4":
        for r in (rules or {}).get("rules", []):
            if r["enforcement"] != "hard":
                continue
            for i in r["claims"]:
                n = direct_nonenc(C[i], sources) if i in C else 0
                if n < 2 or C[i]["verdict"] != "approved":
                    add("J12", r["id"], f"강제 규칙의 근거 {i}: 이 악기를 직접 말하는 비백과 {n}/2, 판정 {C[i]['verdict'] if i in C else '없음'}")
        if rules and any("check" in r for r in rules["rules"]):  # P2-F.1: check 칸이 있는 규칙 파일만
            import ike_rule_check
            for e in ike_rule_check.check_rules(rules, data, patch_claims)["errors"]:
                add(e["code"], e["rule"], e["msg"])
    for x in manual_items(data):
        if x["code"] == "V01":
            add("V01", x["claim"], x["what"])
        elif ike_release.released(C[x["claim"]]) and decision(x, manual) != "ok":
            add(x["code"], x["claim"], x["what"] + (f" → 판단: {decision(x, manual)}" if decision(x, manual) else ""))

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
        want = ike_release.build(data, release.get("generated_from", {}))
        for layer in want["layers"]:
            got = {e["claim_id"]: e for e in release.get("layers", {}).get(layer, [])}
            for e in want["layers"][layer]:
                if got.pop(e["claim_id"], None) != e:
                    add("R01", e["claim_id"], "배포 데이터가 주장 데이터와 다르거나 빠짐")
            for cid in got:
                c = C.get(cid)
                add("R02" if c and c["verdict"] not in ("approved", "conditional") or c and any(f["code"] == "J07" and f["where"] == cid for f in F) else "R01", cid, "배포하면 안 되는 주장이 들어 있음")
        if release.get("source_dependence") != want.get("source_dependence"):
            add("R05", "source_dependence", "출처 편중 숫자가 다름")
        if release.get("capability_matrix") != want["capability_matrix"]:
            add("R01", "capability_matrix", "연결표가 다름")
        for f in sorted(set(want["application"]) | set(release.get("application", {}))):
            if release.get("application", {}).get(f) != want["application"].get(f):
                add("R04", f, f"적용 제한이 판정과 다름: {release.get('application', {}).get(f, {}).get('status', '없음')}, 맞는 값은 {want['application'].get(f, {}).get('status', '없음')}")
    return F


def manual_items(data):
    """사람이나 다른 세션이 판단할 것(M01~M04, 프로토콜 11장)과 V01. 문헌 주장만 본다."""
    sources = {s["source_id"]: s for s in data["sources"]}
    terms = [t.lower() for t in data.get("subject_terms", [data["instrument"]])]
    move = next((c["approved_value"] for c in data["claims"] if c["profile_field"] == "transposition_semitones" and c["verdict"] == "approved"), 0)
    out = []
    for c in data["claims"]:
        if c["layer"] not in LITERATURE or c["claim_type"] == "design":
            continue

        def item(code, what):
            out.append({"code": code, "claim": c["id"], "wording_rev": c["wording_rev"], "what": what})  # noqa: B023
        yes = [(k, e) for k, e in enumerate(c["evidence"]) if e["supports"] == "yes" and e["read"] == "full" and e.get("excerpt_type") != "heading" and e.get("excerpt")]
        nameless = [k for k, e in yes if not any(re.search(rf"\b{re.escape(t)}", e["excerpt"].lower()) for t in terms)]
        if nameless:
            item("M01", f"인용문에 악기 이름이 없음: 근거 {nameless}")
        by_site = {}
        for _, e in yes:
            s = sources.get(e["source_id"])
            if s:
                by_site.setdefault(site(s["url"]), set()).add(e.get("origin_group") or s["origin_group"])
        for w, gs in by_site.items():
            if len(gs) > 1:
                item("M02", f"{w} 한 사이트를 그룹 {sorted(gs)}로 나눠 셈")
        wide = WIDE_RE.findall(c["statement"])
        if wide:
            item("M03", f"비교·최상·전칭 표현 {sorted(set(wide))}")
        vals = midi_values(c)
        if vals and c["profile_field"].split("[")[0] in PITCH_FIELDS and c["verdict"] in ("approved", "conditional"):
            seen = [m for m in (excerpt_midis(e, move) for _, e in yes) if m]
            if not seen:
                item("M04", f"승인 값 {vals}을 비교할 음이름이 인용문에 없음")
            elif any(v not in {n for m in seen for n in m} for v in vals):
                item("V01", f"승인 값 {vals}이 근거로 센 인용문의 음 {sorted({n for m in seen for n in m})}에 없음")
    return out


def decision(x, manual) -> str | None:
    """현재 문장에 대한 판단만 유효하다."""
    d = [m for m in manual or [] if (m["code"], m["claim"], m["wording_rev"], m["what"]) == (x["code"], x["claim"], x["wording_rev"], x["what"])]
    return d[-1]["decision"] if d else None


def review_targets(data):
    """비교 검토 대상(프로토콜 7장)."""
    prem = {p for c in data["claims"] for p in c["premises"]}
    out = {}
    for c in data["claims"]:
        if c["claim_type"] == "design":
            continue
        unread = not ike_release.wording_reviewed(c)
        why = [n for n, t in (("보류", c["verdict"] == "held"), ("현재 문장 미검토", unread),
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
    ap.add_argument("--rules", type=Path, help="작곡 규칙(v4: 강제 규칙의 근거를 검사)")
    ap.add_argument("--patch-claims", type=Path, help="음원 주장. check 칸이 있는 규칙의 근거를 찾는 데 쓴다")
    ap.add_argument("--list-review-targets", action="store_true")
    ap.add_argument("--list-manual", action="store_true", help="수동 확인 목록과 지금까지의 판단")
    ap.add_argument("--manual", type=Path, help="기본값은 주장 데이터 옆의 manual_checks.json")
    a = ap.parse_args()
    load = lambda p: json.loads(p.read_text(encoding="utf-8")) if p else None  # noqa: E731
    data = load(a.claims)
    if a.list_review_targets:
        for k, v in review_targets(data).items():
            print(k, ", ".join(v))
        return 0
    mp = a.manual or a.claims.parent / "manual_checks.json"
    manual = load(mp)["checks"] if mp.is_file() else None
    if a.list_manual:
        for x in manual_items(data):
            print(x["code"], x["claim"], f"rev {x['wording_rev']}", x["what"], "→", decision(x, manual) or "미확인")
        return 0
    f = validate(data, text_dir=a.text_dir, baseline=load(a.baseline), release=load(a.release), manual=manual, rules=load(a.rules), patch_claims=load(a.patch_claims))
    n = {s: sum(x["severity"] == s for x in f) for s in ("error", "warning", "unverifiable")}
    if a.json:
        a.json.write_text(json.dumps({"file": a.claims.name, "sha256": hashlib.sha256(a.claims.read_bytes()).hexdigest(), "counts": n, "findings": f}, ensure_ascii=False, indent=1), encoding="utf-8")
    for x in f:
        print(f"{x['severity']:12} {x['code']} {x['where']}: {x['message']}")
    print(f"오류 {n['error']}, 경고 {n['warning']}, 검증 불가 {n['unverifiable']}")
    return 1 if n["error"] else 2 if n["unverifiable"] else 0


if __name__ == "__main__":
    sys.exit(main())
