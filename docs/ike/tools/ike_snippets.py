#!/usr/bin/env python3
"""블라인드 세션에 줄 발췌 묶음. 질문마다 커밋해 둔 낱말(정규식)로 본문을 찾아 앞뒤 문맥만 담는다. 고르는 데 사람이 끼지 않는다.

  python docs/ike/tools/ike_snippets.py docs/ike/violin/blind_questions.json --text-dir build/ike_violin/txt --pool docs/ike/violin/source_pool.json --out 묶음.md --log 기록.json

- 질문마다 문서별로 돌아가며 하나씩 고른다. 한 문서가 자리를 다 차지하지 못한다. 문서 안에서는 서로 다른 낱말이 많이 든 곳이 먼저다.
- 몇 군데가 나왔고 몇 군데를 주었는지, 하나도 안 나온 문서가 무엇인지 기록에 남긴다.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path


def windows(text: str, pats, before: int, after: int) -> list[tuple[int, int, int]]:
    """(시작, 끝, 서로 다른 낱말 수). 겹치는 창은 합친다."""
    hits = sorted((m.start(), k) for k, p in enumerate(pats) for m in p.finditer(text))
    out = []
    for pos, k in hits:
        a, b = max(0, pos - before), min(len(text), pos + after)
        if out and a <= out[-1][1] and b - out[-1][0] <= 3 * (before + after):
            out[-1][1] = b
            out[-1][2].add(k)
        else:
            out.append([a, b, {k}])
    return [(a, b, len(s)) for a, b, s in out]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("questions", type=Path)
    ap.add_argument("--text-dir", type=Path, required=True)
    ap.add_argument("--pool", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--log", type=Path, required=True)
    a = ap.parse_args()
    q, pool = (json.loads(p.read_text(encoding="utf-8")) for p in (a.questions, a.pool))
    cfg = q["snippets"]
    texts = {s["stem"]: re.sub(r"\s+", " ", (a.text_dir / f"{s['stem']}.txt").read_text(encoding="utf-8").replace("\u00a0", " ")).strip() for s in pool["given"]}
    out, log = ["# 발췌 묶음", "질문마다 정해 둔 낱말로 찾은 곳이다. 파일 이름이 출처다. 더 필요하면 texts/에서 Grep으로 찾는다."], {}
    for x in q["questions"]:
        pats = [re.compile(w, re.I) for w in x["words"]]
        per = {k: sorted(windows(t, pats, cfg["before"], cfg["after"]), key=lambda w: -w[2]) for k, t in texts.items()}
        picked, depth = [], 0
        while len(picked) < cfg["per_question"] and any(len(v) > depth for v in per.values()):
            picked += [(k, v[depth]) for k, v in sorted(per.items(), key=lambda kv: -(kv[1][depth][2] if len(kv[1]) > depth else 0)) if len(v) > depth]
            depth += 1
        picked = picked[:cfg["per_question"]]
        out += ["", f"## {x['id']} {x['ask']}"] + [f"[{k}] …{texts[k][s:e]}…" for k, (s, e, _) in sorted(picked)]
        log[x["id"]] = {"found": sum(map(len, per.values())), "given": len(picked), "files_with_hits": sum(bool(v) for v in per.values()), "given_files": sorted({k for k, _ in picked})}
    s = "\n".join(out)
    a.out.write_text(s, encoding="utf-8")
    a.log.write_text(json.dumps({"schema": "ike.snippet_log.v1", "questions_sha256": hashlib.sha256(a.questions.read_bytes()).hexdigest(), "files_searched": len(texts), "chars_all": sum(map(len, texts.values())), "chars_given": len(s), "by_question": log}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"본문 {sum(map(len, texts.values()))}자 → 묶음 {len(s)}자")
    print({k: f"{v['given']}/{v['found']}" for k, v in log.items()})


if __name__ == "__main__":
    main()
