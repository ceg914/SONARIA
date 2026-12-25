"""사용량 보고서를 만든다. build/p2e2_usage.json(마지막으로 잰 값)과 build/p2e2_checks.jsonl(시작 전 점검)을 읽는다. 인계는 없다."""
import json
from pathlib import Path
r = json.loads(Path('build/p2e2_usage.json').read_text()); ck = [json.loads(x) for x in Path('build/p2e2_checks.jsonl').read_text().split('\n') if x]; H = 0
A = {k.split(':')[1]: v for k, v in r['agents'].items()}; m, ind = r['main']['new_tokens'], r['agents_total']['new_tokens']; tot = H + m + ind; f = lambda n: f'{n:,}'
g = lambda *ks: sum(A[k]['new_tokens'] for k in ks); lim = [('목표', 1000000, tot), ('독립 검토', 610000, ind), ('본 작업 중단선', 1150000, next(c['total'] for c in ck if c['t'] == '둘째 재검토 직전') + g('p2e2_reread2', 'p2e2_reread2_failed')), ('절대 상한', 1400000, tot)]
json.dump(dict(schema='ike.stage_usage.v1', stage='P2-E2', date='2026-12-25', unit='새 토큰(입력, 캐시에 새로 쓴 것, 출력)', handover_estimate=H, main=r['main'], sessions=A, independent_total=ind, total=tot, limits={a: b for a, b, _ in lim}, checkpoints=ck), open('docs/ike/common/p2e2_usage.json', 'w'), ensure_ascii=False, indent=1)
N = dict(p2e2_blind_trombone='블라인드(트롬본)', p2e2_blind_tuba='블라인드(튜바)', p2e2_compare='비교 검토(두 악기)', p2e2_reread='재검토', p2e2_reread2='둘째 재검토', p2e2_reread2_failed='둘째 재검토(파일을 못 찾고 끝남)')
over = tot - 1000000
Path('docs/ike/IKE_P2E2_USAGE_REPORT.md').write_text(f"""# P2-E2 사용량 보고서

2026-12-25. 단위는 새 토큰(입력, 캐시에 새로 쓴 것, 출력)이다. 캐시에서 다시 읽은 것은 세지 않는다. 모델은 모두 Claude이고 다른 회사의 모델은 부르지 않았다. 원자료는 `common/p2e2_usage.json`이다.

**합계는 {f(tot)}이다. 목표 100만을 {f(abs(over))} {'넘었고' if over > 0 else '남겼고'} 절대 상한 140만 안이다.** 마지막 점검까지의 값이라 그 뒤의 커밋과 보고 몫은 빠져 있다. 앞 단계(P2-E1)의 사용량은 넣지 않았다.

| 한도 | 값 | 쓴 것 | 결과 |
|---|---|---|---|
""" + '\n'.join(f"| {a} | {f(b)} | {f(c)} | {'지킴' if c <= b else '넘음'} |" for a, b, c in lim) + f"""

본 작업 중단선은 마지막 검토 세션이 끝난 때의 값으로 본다. 그 뒤에는 새 조사나 검토 세션을 열지 않고 반영, 시험, 보고서만 했다.

## 몫

| 몫 | 새 토큰 |
|---|---|
| 본 세션 | {f(m)} |
""" + '\n'.join(f"| {N.get(k, k)} | {f(v['new_tokens'])} |" for k, v in A.items()) + f"""

## 시작 전 점검

| 때 | 합계 | 다음 일의 어림 | 시작 |
|---|---|---|---|
""" + '\n'.join(f"| {c['t']} | {f(c['total'])} | {f(c['next'])} | {'예' if c['may_start'] else '아니오'} |" for c in ck) + f"""

합계와 다음 일의 어림에 뒤에 남은 검토 몫(블라인드 전 7만, 비교 검토 전 10만, 재검토 전 4만)을 더해 115만과 견주었다. 둘째 재검토부터는 더할 몫이 없다.

## 어림과 견주면

| 일 | 어림 | 실제 |
|---|---|---|
| 블라인드 둘 | 120,000 | {f(g('p2e2_blind_trombone', 'p2e2_blind_tuba'))} |
| 비교 검토 | 130,000 | {f(g('p2e2_compare'))} |
| 재검토(두 번) | 120,000(반영 포함) | {f(g(*[k for k in A if 'reread' in k]))} |
| 본 세션 | {f(1000000 - 330000)} | {f(m)} |

## 어디에 썼나

- 비교 검토가 어림보다 조금 많았고 재검토는 적었다. 첫 재검토에서 악기 주장의 이의가 하나뿐이라 둘째 묶음이 작았다.
- 본 세션이 가장 크다. 계획을 쓰기 전에 이미 23만이었고(긴 문맥을 다시 캐시에 쓴 몫 포함), 도중에 한 번 요약되었다.

독립 검토 합계는 {f(ind)}이다. 다음 단계는 새 세션에서 시작하는 편이 싸다.
""")
print(tot, ind, m)
