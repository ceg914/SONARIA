#!/usr/bin/env python3
"""UI 글꼴 받기: resources/fonts/fonts.lock.json의 고정 버전을 npm 레지스트리에서 받아 SHA-256을 확인하고 푼다.

  python tools/fetch_fonts.py                  # 내려받기
  python tools/fetch_fonts.py --from-dir DIR   # 이미 받은 .tgz가 있는 디렉터리에서(오프라인)

압축 안의 경로는 lock 파일에 적힌 것만 꺼낸다(경로 탈출 방지). 받은 글꼴은 Git에 넣지 않는다.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
import tarfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FONTS = ROOT / "resources" / "fonts"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from-dir", type=Path)
    a = ap.parse_args()
    lock = json.loads((FONTS / "fonts.lock.json").read_text(encoding="utf-8"))
    ok = True
    for pkg in lock["packages"]:
        fname = pkg["url"].rsplit("/", 1)[1]
        if a.from_dir:
            cands = [a.from_dir / fname, a.from_dir / f"{pkg['name'].replace('@', '').replace('/', '-')}-{pkg['version']}.tgz"]
            src = next((c for c in cands if c.is_file()), None)
            if src is None:
                print("없음:", fname)
                ok = False
                continue
            data = src.read_bytes()
        else:
            with urllib.request.urlopen(pkg["url"], timeout=60) as r:  # noqa: S310 - 고정 HTTPS 주소
                data = r.read()
        if hashlib.sha256(data).hexdigest() != pkg["sha256"]:
            print("해시 불일치:", pkg["name"])
            ok = False
            continue
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
            for member, (out_name, digest) in pkg["files"].items():
                f = tf.extractfile(member)
                if f is None:
                    print("압축 안에 없음:", member)
                    ok = False
                    continue
                blob = f.read()
                if hashlib.sha256(blob).hexdigest() != digest:
                    print("파일 해시 불일치:", out_name)
                    ok = False
                    continue
                (FONTS / out_name).write_bytes(blob)
                print("설치:", out_name)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
