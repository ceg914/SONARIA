"""사용량 보고서를 만든다. build/p2e1_usage.json(마지막으로 잰 값)과 build/p2e1_checks.jsonl(시작 전 점검)을 읽는다. 인계 21만은 앞 세션이 준 값이다."""
import json
from pathlib import Path
r = json.loads(Path('build/p2e1_usage.json').read_text()); ck = [json.loads(x) for x in Path('build/p2e1_checks.jsonl').read_text().split('\n') if x]; H = 210000
A = {k.split(':')[1]: v for k, v in r['agents'].items()}; m, ind = r['main']['new_tokens'], r['agents_total']['new_tokens']; tot = H + m + ind; f = lambda n: f'{n:,}'
g = lambda *ks: sum(A[k]['new_tokens'] for k in ks); lim = [('목표', 1000000, tot), ('독립 검토', 610000, ind), ('본 작업 중단선', 1150000, next(c['total'] for c in ck if c['t'] == '둘째 재검토 직전') + g('p2e1_reread2')), ('절대 상한', 1400000, tot)]
json.dump(dict(schema='ike.stage_usage.v1', stage='P2-E1', date='2026-12-25', unit='새 토큰(입력, 캐시에 새로 쓴 것, 출력)', handover_estimate=H, main=r['main'], sessions=A, independent_total=ind, total=tot, limits={a: b for a, b, _ in lim}, checkpoints=ck), open('docs/ike/common/p2e1_usage.json', 'w'), ensure_ascii=False, indent=1)
N = dict(p2e1_blind_trumpet='블라인드(트럼펫)', p2e1_blind_horn='블라인드(호른)', p2e1_compare='비교 검토(두 악기)', p2e1_reread='재검토', p2e1_reread2='둘째 재검토')
over = tot - 1000000
Path('docs/ike/IKE_P2E1_USAGE_REPORT.md').write_text(f"""# P2-E1 사용량 보고서

2026-12-25. 단위는 새 토큰(입력, 캐시에 새로 쓴 것, 출력)이다. 캐시에서 다시 읽은 것은 세지 않는다. 모델은 모두 Claude이고 다른 회사의 모델은 부르지 않았다. 원자료는 `common/p2e1_usage.json`이다.

**합계는 {f(tot)}이다. 목표 100만을 {f(over)} 넘었고 절대 상한 140만 안이다.** 마지막 점검까지의 값이라 그 뒤의 커밋과 보고 몫은 빠져 있다.

| 한도 | 값 | 쓴 것 | 결과 |
|---|---|---|---|
""" + '\n'.join(f"| {a} | {f(b)} | {f(c)} | {'지킴' if c <= b else '넘음'} |" for a, b, c in lim) + f"""

본 작업 중단선은 마지막 검토 세션이 끝난 때의 값으로 본다. 그 뒤에는 새 조사나 검토 세션을 열지 않고 반영, 시험, 보고서만 했다.

## 몫

| 몫 | 새 토큰 |
|---|---|
| 앞 세션의 인계(받은 값) | {f(H)} |
| 본 세션 | {f(m)} |
""" + '\n'.join(f"| {N.get(k, k)} | {f(v['new_tokens'])} |" for k, v in A.items()) + f"""

## 시작 전 점검

| 때 | 합계 | 다음 일의 어림 | 시작 |
|---|---|---|---|
""" + '\n'.join(f"| {c['t']} | {f(c['total'])} | {f(c['next'])} | {'예' if c['may_start'] else '아니오'} |" for c in ck) + f"""

계획의 식은 합계와 다음 일에 재검토 몫 7만을 더해 115만과 견주는 것이다. 재검토를 시작할 때부터는 그 몫을 쓰는 중이라 더하지 않았다. 마지막 줄의 "아니오"는 새 조사나 검토를 더 시작하지 않는다는 뜻이고, 남은 일은 보고서·시험 몫으로 했다.

## 어림과 견주면

| 일 | 어림 | 실제 |
|---|---|---|
| 블라인드 둘 | 130,000 | {f(g('p2e1_blind_trumpet', 'p2e1_blind_horn'))} |
| 비교 검토 | 130,000 | {f(g('p2e1_compare'))} |
| 재검토(두 번) | 70,000 | {f(g('p2e1_reread', 'p2e1_reread2'))} |
| 본 세션(위 세션과 인계를 뺀 나머지) | {f(1000000 - H - 330000)} | {f(m)} |

## 왜 넘었나

- 독립 세션은 어림과 거의 같았다. 넘은 것은 거의 본 세션이다.
- 본 세션이 도중에 한 번 요약되어 새 문맥을 다시 캐시에 썼다.
- 재검토가 비교 검토보다 엄격해 이의가 많았고, 반영과 묶음 만들기를 한 번 더 했다.

독립 검토 합계는 {f(ind)}이다. 다음에는 조사와 측정을 마친 뒤 비교 검토 앞에서 세션을 나눈다.
""")
print(tot, ind, m)
