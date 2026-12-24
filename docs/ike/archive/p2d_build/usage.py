"""사용량 보고서를 만든다. 인자: 본 세션 기록. 인계 몫 18만은 어림이다."""
import json, subprocess, sys
r = json.loads(subprocess.run([sys.executable, 'docs/ike/tools/ike_usage.py', '--main', sys.argv[1], '--sessions', 'build/ike_sessions'], capture_output=True, text=True, check=True).stdout)
H = 180000; A = {k.split(':')[1]: v for k, v in r['agents'].items()}; m = r['main']['new_tokens']; ind = r['agents_total']['new_tokens']; tot = H + m + ind; f = lambda n: f'{n:,}'
pts = [('측정 계획 전', 142022), ('블라인드 뒤', 293445), ('주장을 쓰기 전', 335998), ('규칙을 쓰기 전', 396070), ('비교 검토 시작', 430694), ('비교 검토 뒤', 611087), ('둘째 재검토 뒤', 724514), ('보고서 초안 뒤', 756760), ('마지막 점검', m + ind)]
lim = [('전체 목표', 700000, tot), ('독립 검토', 400000, ind), ('본 작업 중단선', 850000, tot), ('전체 절대 상한', 1000000, tot)]
json.dump(dict(schema='ike.stage_usage.v1', stage='P2-D', date='2026-12-24', unit='새 토큰(입력, 캐시에 새로 쓴 것, 출력)', handover_estimate=H, main=r['main'], sessions=A, independent_total=ind, total=tot, limits={a: b for a, b, _ in lim}, checkpoints=[dict(when=a, measured=b, with_handover=b + H) for a, b in pts]), open('docs/ike/timpani/p2d_usage.json', 'w'), ensure_ascii=False, indent=1)
N = dict(p2d_blind='블라인드', p2d_compare='비교 검토', p2d_reread='재검토', p2d_reread2='둘째 재검토')
t = f"""# P2-D 사용량 보고서

2026-12-24. 단위는 새 토큰이다. 입력, 캐시에 새로 쓴 것, 출력을 더했고 캐시에서 다시 읽은 것은 뺐다. 원자료는 [p2d_usage.json](timpani/p2d_usage.json)이다.

**목표와 본 작업 중단선을 넘었다. 절대 상한은 지켰다.**

| | 정한 값 | 실제 | 결과 |
|---|---:|---:|---|
""" + ''.join(f"| {a} | {f(b)} | {f(c)} | {f(c-b)+' 넘음' if c > b else '넘지 않음'} |\n" for a, b, c in lim) + f"""
마지막 점검 뒤의 커밋, 파일 보내기, 마무리 말은 들어 있지 않다. 1만~2만으로 어림한다.

## 몫

| | 새 토큰 | 출력 |
|---|---:|---:|
| 인계 준비(앞 세션, 어림) | {f(H)} | |
| 본 세션 | {f(m)} | {f(r['main']['output_tokens'])} |
""" + ''.join(f"| {N[k]} | {f(v['new_tokens'])} | {f(v['output_tokens'])} |\n" for k, v in A.items()) + f"""| **합계** | **{f(tot)}** | |

## 점검 기록

| 때 | 잰 값 | 인계 몫을 더한 값 |
|---|---:|---:|
""" + ''.join(f"| {a} | {f(b)} | {f(b+H)} |\n" for a, b in pts) + f"""
## 어림과 견주면

| 일 | 계획 | 실제 |
|---|---:|---:|
| 본 세션(계획까지 + 조사·측정·규칙 + 보고서와 시험) | 350,000 | {f(m)} |
| 블라인드 | 100,000 | {f(A['p2d_blind']['new_tokens'])} |
| 비교 검토 | 80,000 | {f(A['p2d_compare']['new_tokens'])} |
| 재검토 | 15,000 | {f(A['p2d_reread']['new_tokens'] + A['p2d_reread2']['new_tokens'])} |

## 왜 넘었나

- 본 세션이 어림보다 {f(m-350000)} 더 썼다. 도중에 문맥이 한 번 요약됐고, 요약과 도구 설명, 고칠 파일을 다시 읽었다.
- 비교 검토가 어림보다 46,884 더 썼다. 읽은 본문과 측정값이 많았다.
- 비교 검토 뒤의 611,087에 인계 몫을 더하면 791,087이다. 다음 일과 보고서 몫을 더하면 85만을 넘으므로 멈췄어야 했다. 인계 몫을 더하지 않고 읽은 것이 잘못이다.

다음 단계에서는 `ike_usage.py`에 넘길 때부터 인계 몫을 더한 값으로 읽고, 독립 세션을 부르기 직전마다 다시 잰다.
"""
open('docs/ike/IKE_P2D_USAGE_REPORT.md', 'w').write(t); print(tot, m, ind)
