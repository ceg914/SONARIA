#!/usr/bin/env python3
"""비교 검토 세션에 줄 폴더를 만든다: packet.md, 그 주장들이 쓰는 본문만, 측정 파일과 명세.

  python docs/ike/tools/ike_box.py 주장.json --only ID,ID --out build/ike_sessions/g1_in --also 측정.json --also 명세.md [--rules 규칙.json]
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ike_packet  # noqa: E402

TEXTS = ike_packet.REPO / "build/ike_cache/txt"


def build(data: dict, out: Path, only=None, also=(), rules=None, extra: str = "", n: int = 220) -> dict:
    shutil.rmtree(out, ignore_errors=True)
    (out / "texts").mkdir(parents=True)
    use = {e["source_id"] for c in data["claims"] if not only or c["id"] in only for e in c["evidence"]}
    s = ike_packet.packet(data, TEXTS, only, n, "texts", use)
    if rules:
        s += "\n\n# 작곡 규칙\n" + "\n".join(json.dumps({k: v for k, v in r.items() if k != "layers"}, ensure_ascii=False) for r in rules["rules"])
    (out / "packet.md").write_text(s + extra, encoding="utf-8")
    for x in data["sources"]:
        if x["source_id"] in use and "cache_stem" in x:
            shutil.copy(TEXTS / f"{x['cache_stem']}.txt", out / "texts")
    for p in also:
        shutil.copy(p, out)
    return {"packet_chars": len(s), "files": sorted(str(p.relative_to(out)) for p in out.rglob("*") if p.is_file())}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("claims", type=Path)
    ap.add_argument("--only")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--also", type=Path, action="append", default=[])
    ap.add_argument("--rules", type=Path)
    a = ap.parse_args()
    load = lambda p: json.loads(p.read_text(encoding="utf-8"))  # noqa: E731
    print(json.dumps(build(load(a.claims), a.out, set(a.only.split(",")) if a.only else None, a.also, load(a.rules) if a.rules else None), ensure_ascii=False))


if __name__ == "__main__":
    main()
