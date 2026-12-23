#!/usr/bin/env python3
"""주장 데이터의 출처를 내려받아 본문 캐시를 만든다(인용문 대조용). 캐시는 저장소에 넣지 않는다(build/는 .gitignore 대상).

  python docs/ike/tools/ike_fetch.py docs/ike/flute/claims.json --cache build/ike_cache          # 없는 것만 받기
  python docs/ike/tools/ike_fetch.py --convert 원문.html 본문.txt                                 # 변환만
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from html.parser import HTMLParser
from pathlib import Path

BLOCK_IN = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "section", "table", "dd", "dt"}
BLOCK_OUT = {"p", "li", "tr", "h1", "h2", "h3", "h4", "h5"}
SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "header"}


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        self.skip += tag in SKIP
        if tag in BLOCK_IN:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in SKIP:
            self.skip = max(0, self.skip - 1)
        if tag in BLOCK_OUT:
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def html_to_text(html: str) -> str:
    p = _Text()
    p.feed(html)
    t = re.sub(r"[ \t\r\f\v]+", " ", "".join(p.out))
    return re.sub(r"\n\s*\n+", "\n", t)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("claims", type=Path, nargs="?")
    ap.add_argument("--cache", type=Path, default=Path("build/ike_cache"))
    ap.add_argument("--convert", nargs=2, type=Path)
    a = ap.parse_args()
    if a.convert:
        a.convert[1].write_text(html_to_text(a.convert[0].read_text(encoding="utf-8", errors="replace")), encoding="utf-8")
        return
    raw, txt = a.cache / "raw", a.cache / "txt"
    raw.mkdir(parents=True, exist_ok=True)
    txt.mkdir(parents=True, exist_ok=True)
    for s in json.loads(a.claims.read_text(encoding="utf-8"))["sources"]:
        stem = s.get("cache_stem")
        if not stem or (txt / f"{stem}.txt").is_file():
            continue
        url = s.get("permalink") or s["url"]
        ext = Path(s["url"].split("?")[0]).suffix.lower()
        dst = raw / f"{stem}{ext if ext in ('.pdf', '.xml') else '.html'}"
        r = subprocess.run(["curl", "-sSL", "--fail", "--max-time", "40", "-A", "Mozilla/5.0 (IKE source check)", "-o", str(dst), "--", url], capture_output=True, text=True)
        if r.returncode:
            print("실패", s["source_id"], url, r.stderr.strip()[:160])
            continue
        if dst.suffix == ".pdf":
            subprocess.run(["pdftotext", str(dst), str(txt / f"{stem}.txt")], check=True)
        else:
            t = dst.read_text(encoding="utf-8", errors="replace")
            (txt / f"{stem}.txt").write_text(t if dst.suffix == ".xml" else html_to_text(t), encoding="utf-8")
        print("받음", s["source_id"], url)


if __name__ == "__main__":
    main()
