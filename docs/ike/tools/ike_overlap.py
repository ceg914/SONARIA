#!/usr/bin/env python3
"""주장의 근거 문장이 다른 단체의 본문과 겹치는지 잰다(TD-74). 판정하지 않고 후보만 낸다.

  python docs/ike/tools/ike_overlap.py docs/ike/violin/research.json --cache build/ike_cache/txt --a stevens --b philharmonia [--also wikipedia] [--only ID,ID] --out 결과.json

문장마다: run = 상대 본문과 이어서 겹치는 가장 긴 낱말 수, jaccard = 상대의 한 문장과 겹치는 뜻 있는 낱말의 비율(짧은 쪽 기준),
near = 바로 앞이나 뒤 문장의 run, page_run = 페이지 전체에서 가장 긴 겹침.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ike_validate as V  # noqa: E402

STOP = set("a an the of to in on at by for with and or is are be as it its this that these those which can may from not but if than then into over also very more most one two when used use using".split())


def words(s: str) -> list[str]:
    return re.findall(r"[a-z0-9♯♭#]+", s.lower().replace("’", "'").replace("'", ""))


def sentences(text: str) -> list[str]:
    """줄바꿈과 마침표로 자른다. 표의 칸도 한 줄이다."""
    out = []
    for line in re.split(r"\n+", text):
        out += [x.strip() for x in re.split(r"(?<=[.!?;])\s+", V.norm(line)) if words(x)]
    return out


def longest_run(a: list[str], b: list[str]) -> tuple[int, str]:
    best, end, prev = 0, 0, {}
    pos: dict[str, list[int]] = {}
    for j, w in enumerate(b):
        pos.setdefault(w, []).append(j)
    for i, w in enumerate(a):
        cur = {j: prev.get(j - 1, 0) + 1 for j in pos.get(w, ())}
        for n in cur.values():
            if n > best:
                best, end = n, i + 1
        prev = cur
    return best, " ".join(a[end - best:end])


def content(ws) -> set[str]:
    return {w for w in ws if w not in STOP and len(w) > 2}


def locate(sents: list[str], excerpt: str) -> tuple[int, int]:
    """인용문이 걸친 문장의 처음과 끝."""
    x, joined, spans = V.norm(excerpt), "", []
    for s in sents:
        spans.append((len(joined), len(joined) + len(s)))
        joined += s + " "
    k = joined.find(x)
    if k < 0:
        return -1, -1
    hit = [n for n, (p, q) in enumerate(spans) if p < k + len(x) and q > k]
    return hit[0], hit[-1]


def compare(sents, i, j, other_sents, other_words):
    ws = words(" ".join(sents[i:j + 1]))
    run = max(((*longest_run(ws, w), k) for k, w in other_words.items()), default=(0, "", None))
    c = content(ws)
    best = (0.0, "", None)
    for k, ss in other_sents.items():
        for s in ss:
            d = content(words(s))
            if min(len(c), len(d)) >= 3:
                q = len(c & d) / min(len(c), len(d))
                if q > best[0]:
                    best = (round(q, 2), s[:200], k)
    near = max((longest_run(words(sents[n]), w)[0] for n in (i - 1, j + 1) if 0 <= n < len(sents) for w in other_words.values()), default=0)
    return {"run": run[0], "run_text": run[1] if run[0] >= 5 else "", "run_page": run[2] if run[0] >= 5 else None, "jaccard": best[0],
            "closest": best[1] if best[0] >= 0.5 else "", "near": near}


def analyse(data: dict, cache: Path, a: str, b: str, only=None) -> list[dict]:
    S = {s["source_id"]: s for s in data["sources"]}
    stems = lambda g: sorted({s["cache_stem"] for s in S.values() if s["origin_group"] == g and s.get("cache_stem")})  # noqa: E731
    T = {k: sentences((cache / f"{k}.txt").read_text(encoding="utf-8", errors="replace")) for g in (a, b) for k in stems(g)}
    W = {k: words(" ".join(v)) for k, v in T.items()}
    page = {}
    rows = []
    for c in data["claims"]:
        if c["verdict"] not in ("approved", "conditional") or (only and c["id"] not in only):
            continue
        ev = [e for e in c["evidence"] if e["supports"] == "yes" and e.get("source_id") in S]
        G = {S[e["source_id"]]["origin_group"] for e in ev}
        if not only and not {a, b} <= G:
            continue
        for e in ev:
            g = S[e["source_id"]]["origin_group"]
            if g not in (a, b):
                continue
            st, o = S[e["source_id"]]["cache_stem"], b if g == a else a
            i, j = locate(T[st], e["excerpt"])
            if i < 0:
                rows.append({"claim": c["id"], "source": e["source_id"], "error": "인용문을 찾지 못함"})
                continue
            os_, ow = {k: T[k] for k in stems(o)}, {k: W[k] for k in stems(o)}
            if st not in page:
                page[st] = max((longest_run(W[st], w)[0] for w in ow.values()), default=0)
            rows.append({"claim": c["id"], "group": g, "source": e["source_id"], "sentence": " ".join(T[st][i:j + 1])[:400], **compare(T[st], i, j, os_, ow), "page_run": page[st]})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("claims", type=Path)
    ap.add_argument("--cache", type=Path, required=True)
    ap.add_argument("--a", default="stevens")
    ap.add_argument("--b", default="philharmonia")
    ap.add_argument("--only")
    ap.add_argument("--out", type=Path)
    x = ap.parse_args()
    d = json.loads(x.claims.read_text(encoding="utf-8"))
    r = analyse(d, x.cache, x.a, x.b, set(x.only.split(",")) if x.only else None)
    s = json.dumps({"schema": "ike.evidence_overlap.v1", "claims": x.claims.as_posix(), "pair": [x.a, x.b], "rows": r}, ensure_ascii=False, indent=1)
    x.out.write_text(s + "\n", encoding="utf-8") if x.out else print(s)


if __name__ == "__main__":
    main()
