import json,subprocess,sys,re
o=subprocess.run(['bash','/home/user/ext/usage.sh'],capture_output=True,text=True).stdout
main=int(re.search(r'본 (\d+)',o)[1]); ctx=int(re.search(r'문맥 (\d+)',o)[1]); ind=int(re.search(r'독립 (\d+)',o)[1]); tot=main+ind+30000
g=lambda n:json.load(open(f'build/ike_p2c/{n}.usage.json'))
S=[('블라인드(공통)','blind_piano'),('블라인드(두 악기의 차이)','blind_grand_piano'),('비교 검토','compare'),('재검토','reread'),('둘째 재검토','reread2')]
json.dump(dict(schema='ike.usage.p2c.v1',date='2026-12-24',unit='새 토큰(캐시에서 읽은 것은 뺌)',handover_estimate=30000,main=main,main_last_context=ctx,independent=ind,total=tot,sessions={n:{k:g(f)[k] for k in('new_tokens','output_tokens','cache_read','seconds')} for n,f in S},limits=dict(target=1000000,independent=610000,stop=1150000,absolute=1400000)),open('docs/ike/p2c_usage.json','w'),ensure_ascii=False,indent=1)
f=lambda n:f'{n:,}'
CK=[('조사 자료를 받은 뒤',144939),('계획을 커밋하기 전',200612),('음원 측정과 블라인드 뒤',433466),('주장을 쓰기 직전',491081),('작곡 규칙을 만들기 전',602223),('비교 검토 도중',813914),('첫 재검토 뒤',929356),('데이터 확정 뒤',958092),('보고서를 쓴 뒤',1003247),('마지막 점검',tot)]
t=f'''# P2-C 사용량 보고서

2026-12-24. 단위는 새 토큰이다. 입력, 캐시에 새로 쓴 것, 출력을 더했고 캐시에서 다시 읽은 것은 뺐다. 전체에는 앞 세션이 이 작업을 넘겨 준 몫 약 3만(어림)이 들어 있다. 원자료는 [p2c_usage.json](p2c_usage.json).

## 상한과 결과

| | 정한 값 | 실제 | 결과 |
|---|---:|---:|---|
| 전체 목표 | 1,000,000 | {f(tot)} | {"목표 안" if tot<=1000000 else f"목표를 {f(tot-1000000)} 넘음"} |
| 독립 검토 | 610,000 | {f(ind)} | 상한의 {ind/6100:.0f}% |
| 본 작업 중단선 | 1,150,000 | {f(tot)} | {"넘지 않음" if tot<=1150000 else "넘음"} |
| 전체 절대 상한 | 1,400,000 | {f(tot)} | {"넘지 않음" if tot<=1400000 else "넘음"} |

마지막 점검은 이 문서를 만든 때의 값이다. 그 뒤의 커밋과 마무리 말 몫은 들어 있지 않다. 1만~3만쯤으로 어림한다.

## 몫

| | 새 토큰 | 출력 |
|---|---:|---:|
| 인계 준비(앞 세션, 어림) | 30,000 | |
| 본 세션 | {f(main)} | |
'''+''.join(f"| {n} | {f(g(k)['new_tokens'])} | {f(g(k)['output_tokens'])} |\n" for n,k in S)+f'''| **합계** | **{f(tot)}** | |

본 세션은 도중에 문맥이 한 번 요약됐다. 요약한 내용을 다시 읽은 몫이 본 세션에 들어 있다.

## 점검 기록

| 때 | 전체 |
|---|---:|
'''+''.join(f'| {a} | {f(b)} |\n' for a,b in CK)+'''
작업이 끝날 때마다 재고, 다음 일의 어림을 더해 115만을 넘지 않을 때만 시작했다.

## 어림과 견주면

| 일 | 계획 | 실제 |
|---|---:|---:|
'''+f'''| 본 세션 | 550,000 | {f(main)} |
| 블라인드 2개 | 200,000 | {f(g('blind_piano')['new_tokens']+g('blind_grand_piano')['new_tokens'])} |
| 비교 검토 | 150,000 | {f(g('compare')['new_tokens'])} |
| 재검토 | 30,000 | {f(g('reread')['new_tokens']+g('reread2')['new_tokens'])} |

두 악기를 함께 조사해 독립 세션 몫은 악기 하나에 {f(ind//2)}이다. 보고서와 시험 확인에 쓴 몫은 본 세션 안에 섞여 있어 따로 떼지 못했다. "데이터 확정 뒤"부터 마지막 점검까지의 차이 {f(tot-958092)}이 가장 가까운 값이고, 예산 25만 안이다.
'''
open('docs/ike/IKE_P2C_USAGE_REPORT.md','w').write(t); print(o.split('합계')[1],tot)
