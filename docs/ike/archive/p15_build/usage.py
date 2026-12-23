"""p15_usage.json을 만든다. 세션 ID는 적지 않는다."""
import json,subprocess,sys
M=sys.argv[1]  # 본 세션의 대화 기록(jsonl). 원래는 경로를 적어 두었다
d=json.loads(subprocess.check_output([sys.executable,'docs/ike/tools/ike_usage.py','--main',M,'--since','2026-12-23T11:56:30','--sessions','build/ike_sessions']))
STAGE={'시작 문맥 측정: Explore':'시작 문맥 시험','시작 문맥 측정: 도구 하나뿐인 유형':'시작 문맥 시험','시작 문맥 측정':'시작 문맥 시험','perm':'시작 문맥 시험'}
S=[]
for v in d['agents'].values():
    n=v.pop('description'); n={'perm':'파일 접근 권한 시험'}.get(n,n); v.pop('type',None)
    S.append({'session':n,'stage':'클라리넷' if '클라리넷' in n else '체계 개선과 관문',**v})
def tot(st):
    x=[s for s in S if st in(None,s['stage'])]; return {k:sum(s[k] for s in x) for k in('start_context','last_context','new_tokens','output_tokens','cache_read')}
out={"schema":"ike.usage.v2","date":"2026-12-23","script":"docs/ike/tools/ike_usage.py","meaning":{"last_context":"세션이 끝날 때의 문맥 크기. 상한 61만은 이 값의 합","new_tokens":"새로 읽고 쓴 토큰 = 입력 + 캐시 쓰기 + 출력","cache_read":"캐시에서 다시 읽은 토큰. 새 토큰과 더하지 않는다"},
 "limit_last_context":610000,"sessions":S,"totals":{"체계 개선과 관문":tot('체계 개선과 관문'),"클라리넷":tot('클라리넷'),"독립 세션 전체":tot(None)},
 "main_session":{"note":"이 대화. 도구 개발, 시험, 문서가 섞여 있다. 이 파일을 만든 때까지의 값이고 마지막 전달까지 쓴 몫은 들어 있지 않다",**{k:d['main'][k] for k in('responses','new_tokens','output_tokens','cache_read')}},
 "all":{"new_tokens":d['all_new_tokens'],"output_tokens":d['all_output_tokens'],"cache_read":d['all_cache_read']},
 "compare_harp_p1":{"independent_last_context":504895,"independent_new_tokens":613896,"start_context":183736,"main_new_tokens":1124291,"note":"하프는 주장 45개(음원·엔진 문장 15개 포함), 블라인드 질문 10개. 클라리넷은 문헌 주장 42개, 질문 16개이고 음원 문장 22개는 도구가 찍어 검토에 보내지 않았다. 일의 양이 다르다"}}
json.dump(out,open('docs/ike/p15_usage.json','w'),ensure_ascii=False,indent=1)
print(json.dumps(out['totals'],ensure_ascii=False)); print(out['main_session'],out['all'])
