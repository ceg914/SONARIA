"""후속 작업의 사용량을 적는다. python usage.py 본세션기록.jsonl"""
import json, sys
from pathlib import Path
sys.path.insert(0, 'docs/ike/tools'); import ike_usage as U
m = U.summarize(U.read(Path(sys.argv[1]))[0]); g = lambda n: json.load(open(f'build/ike_p2c2/{n}.usage.json'))
S = {'2차 비교 검토': g('compare'), '2차 재검토': g('reread')}; ind = sum(x['new_tokens'] for x in S.values()); tot = m['new_tokens'] + ind
json.dump(dict(schema='ike.usage.p2c2.v1', date='2026-12-24', unit='새 토큰(캐시에서 읽은 것은 뺌)', main=m['new_tokens'], independent=ind, total=tot, sessions={n: {k: x[k] for k in ('new_tokens', 'output_tokens', 'cache_read', 'seconds')} for n, x in S.items()}, limits=dict(target=200000, stop=300000), previous_session_total=1284491), open('docs/ike/p2c2_usage.json', 'w'), ensure_ascii=False, indent=1)
p = Path('docs/ike/IKE_P2C_USAGE_REPORT.md'); H = '\n## 덧붙임: 공통 주장의 2차 검토(새 세션)\n'; s = p.read_text().split(H)[0].rstrip() + '\n'
p.write_text(s + H + f'''
| | 새 토큰 |
|---|---:|
| 본 세션 | {m['new_tokens']:,} |
| 2차 비교 검토 | {S['2차 비교 검토']['new_tokens']:,} |
| 2차 재검토 | {S['2차 재검토']['new_tokens']:,} |
| **합계** | **{tot:,}** |

목표 200,000을 {tot - 200000:,} 넘었고 중단선 300,000은 넘지 않았다. 비교 검토는 어림(5만~10만) 안이다. 넘은 몫은 본 세션에서 나왔다. 첫 응답의 문맥만 약 8만이었다. 커밋과 마무리 말 몫은 들어 있지 않다. 원자료는 [p2c2_usage.json](p2c2_usage.json).

앞 세션의 1,284,491은 위에 따로 있다. 둘을 더하면 P2-C 전체는 {1284491 + tot:,}이다.
'''); print(tot)
