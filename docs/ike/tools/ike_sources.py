#!/usr/bin/env python3
"""여러 악기의 주장 데이터에서 문헌 출처를 모아 등록부를 만든다. 다음 악기를 조사할 때 먼저 찾아보는 목록이다.

  python docs/ike/tools/ike_sources.py docs/ike/common/sources.json docs/ike/flute/claims.json docs/ike/harp/research.json

본문은 저장소에 넣지 않는다(저작권). 본문이 필요하면 url에서 다시 받아 ike_fetch.py로 바꾸고 text_sha256과 비교한다.
"""
import json
import sys
from pathlib import Path

# 악기를 가리지 않고 쓸 수 있는 자료와, 다음 조사에 도움이 되는 사이트 정보. 손으로 적는다
SITES = {
    "timbreandorchestration.org": "Freund·Cutler(Extreme Orchestration)는 악기군마다 introduction·scoring 쪽이 있다. Prout 전사본도 여기 있다. 저자가 달라도 한 그룹으로 센다",
    "personal.stevens.edu": "관현악법 강의록. 03b 현악·하프, 06b 목관, 07a 클라리넷, 15 주법 표(현·관·타악 칸, 종류를 밝히지 않음). 옥타브 표기가 c3=가운데 도",
    "philharmonia.co.uk": "악기별 소개(음역, 음역별 성격, 표기). www를 빼야 열린다",
    "andrewhugill.com": "The Orchestra: A User's Manual. /manuals/<악기>/index.html에 이조 여부 칸이 있다. Philharmonia와 같은 그룹",
    "www.berklee.edu": "악기별 작곡 안내 기사",
    "harpspectrum.org": "하프 전문. www를 빼야 열린다",
    "www.camac-harps.com": "하프 제작사 사양. 줄 번호는 하프 고유 방식",
    "phys.unsw.edu.au": "악기 음향학(관악기 중심). www를 빼야 열린다. 클라리넷은 음마다 쪽이 따로 있고(/music/clarinet/<음>.html) 음 이름은 B♭ 클라리넷의 적는 음",
    "www.yamaha.com": "악기 안내. 한 쪽에 한 주제라 여러 쪽을 받아야 한다. 하프 안내는 404",
    "intmus.github.io": "음악이론 교재. 이조하는 악기와 하지 않는 악기 목록. 음역표는 octatone.com으로 넘긴다",
    "mymusictheory.com": "관현악 악기 전체의 음자리표·이조 목록. 클라리넷은 종류를 나눠 적고, 하프의 종류는 밝히지 않는다",
    "www.vsl.co.at": "본문이 스크립트로만 그려져 읽지 못함",
}


def main():
    out, files = Path(sys.argv[1]), [Path(p) for p in sys.argv[2:]]
    reg = {}
    for f in files:
        d = json.loads(f.read_text(encoding="utf-8"))
        use = {}
        for c in d["claims"]:
            for e in c["evidence"]:
                if e["read"] == "full":
                    use.setdefault(e["source_id"], set()).add(c["profile_field"].split("[")[0])
        for s in d["sources"]:
            if s["kind"] == "repo_measurement":
                continue
            r = reg.setdefault(s["url"], {k: s[k] for k in ("title", "url", "kind", "origin_group", "cache_stem", "text_sha256", "accessed", "permalink", "note") if k in s} | {"used_by": {}})
            r["used_by"][d["instrument"]] = {"source_id": s["source_id"], "fields": sorted(use.get(s["source_id"], ()))}
    out.write_text(json.dumps({"schema": "ike.sources.v1", "generated_by": "docs/ike/tools/ike_sources.py", "generated_from": [str(f) for f in files],
                               "note": "출처가 등록됐다고 새 악기의 주장이 승인되는 것은 아니다. 악기마다 문장을 찾아 다시 대조한다", "sites": SITES,
                               "sources": sorted(reg.values(), key=lambda r: r["url"])}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(reg), "개")


if __name__ == "__main__":
    main()
