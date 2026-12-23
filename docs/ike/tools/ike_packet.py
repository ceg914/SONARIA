#!/usr/bin/env python3
"""비교 검토 세션에 줄 묶음을 만든다. 주장마다 문장·값·인용문과 인용문의 앞뒤 문맥, 수동 확인 항목, 측정값을 한 파일에 담는다.

문서 전체를 주지 않는 대신 본문 캐시의 경로를 적는다. 검토자는 의심나는 것만 연다.
  python docs/ike/tools/ike_packet.py 주장.json --text-dir build/ike_cache/txt --out 묶음.md [--only ID,ID] [--rules 규칙.json]
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ike_validate as V  # noqa: E402

REPO = V.REPO


def context(text: str, x: str, n: int) -> str:
    i = text.find(V.norm(x))
    if i < 0:
        return "(본문에서 찾지 못함)"
    j = i + len(V.norm(x))
    return f"…{text[max(0, i - n):i]}⟦{text[i:j]}⟧{text[j:j + n]}…"


def measured(c) -> str:
    """측정 주장이 가리키는 시험 결과(건반별 표는 뺀다)."""
    e = c["evidence"][0]
    m = json.loads((REPO / e["measured_in"]).read_text(encoding="utf-8"))
    loc = e["locator"].split("/")
    part = m.get("file_checks", {}).get(loc[0]) or m.get("render_checks", {}).get(loc[0]) or m.get(loc[0], {}).get(loc[-1])
    return json.dumps(part, ensure_ascii=False)


def packet(data, text_dir: Path, only=None, n=220, label=None, sources=None) -> str:
    """label: 세션이 보는 본문 폴더 이름. sources: 목록에 넣을 출처(없으면 전부)."""
    src = {s["source_id"]: s for s in data["sources"]}
    txt = {k: V.norm((text_dir / f"{s['cache_stem']}.txt").read_text(encoding="utf-8", errors="replace")) for k, s in src.items() if "cache_stem" in s}
    manual = {}
    for x in V.manual_items(data):
        manual.setdefault(x["claim"], []).append(x)
    out = [f"# 검토 묶음: {data['instrument']} (판 {data['revision']})", f"기본 대상: {data['default_subject']}", "", "## 출처"]
    out += [f"- {k} [{s['kind']}, 그룹 {s['origin_group']}] {s['title']} | 본문 {label or text_dir}/{s['cache_stem']}.txt" + (f" | {s['note']}" if "note" in s else "") for k, s in src.items() if "cache_stem" in s and (sources is None or k in sources)]
    for c in data["claims"]:
        if only and c["id"] not in only:
            continue
        out += ["", f"## {c['id']} [{c['tier']}, {c['layer']}, {c['profile_field']}] 판정 {c['verdict']}", f"문장: {c['statement']}", f"범위: {c['scope']}", f"값: {json.dumps(c['approved_value'], ensure_ascii=False)}"]
        for k, label in (("conditions", "조건"), ("premises", "전제"), ("hold_reason", "보류 사유"), ("needed", "필요한 것"), ("notes", "메모"), ("counter_search", "반증 탐색"), ("capability", "능력")):
            if c.get(k):
                out.append(f"{label}: {c[k] if isinstance(c[k], str) else json.dumps(c[k], ensure_ascii=False)}")
        out += [f"상충: {x['value']} ({x['source']}) — {x['reason']}, 해결 {x['resolved']}" for x in c["conflicts"]]
        if c["review"].get("blind"):
            out.append(f"블라인드: {json.dumps(c['review']['blind'], ensure_ascii=False)}")
        if c["tier"] == "M":
            out.append(f"측정({c['evidence'][0]['measured_in']} {c['evidence'][0]['locator']}): {measured(c)}")
        else:
            for k, e in enumerate(c["evidence"]):
                out.append(f"[{k}] {e['source_id']} {e['supports']} {e.get('excerpt_type', '')}{' | ' + e['pitch_convention'] if 'pitch_convention' in e else ''}{' | ' + e['note'] if 'note' in e else ''}\n    {context(txt[e['source_id']], e['excerpt'], n)}")
        out += [f"수동 {x['code']}: {x['what']}" for x in manual.get(c["id"], [])]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("claims", type=Path)
    ap.add_argument("--text-dir", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--only")
    ap.add_argument("--rules", type=Path)
    ap.add_argument("--context", type=int, default=220)
    a = ap.parse_args()
    d = json.loads(a.claims.read_text(encoding="utf-8"))
    s = packet(d, a.text_dir.resolve(), set(a.only.split(",")) if a.only else None, a.context)
    s += "\n\n# 연결표\n" + "\n".join(json.dumps(r, ensure_ascii=False) for r in d["capability_matrix"])
    if a.rules:
        r = json.loads(a.rules.read_text(encoding="utf-8"))
        s += "\n\n# 작곡 규칙\n" + "\n".join(json.dumps({k: v for k, v in x.items() if k != "layers"}, ensure_ascii=False) for x in r["rules"])
        s += "\n\n확인되지 않은 것: " + json.dumps(r["unconfirmed"], ensure_ascii=False) + "\n\n계산: " + json.dumps(r["derivations"], ensure_ascii=False)
    a.out.write_text(s, encoding="utf-8")
    print(a.out, len(s), "글자")


if __name__ == "__main__":
    main()
