import json,re,hashlib,sys,glob
sys.path.insert(0,'docs/ike/tools')
import ike_validate as V
A=json.load(open('build/p15/cl_blind_answer.json'))
box='build/ike_sessions/cl_blind_in/'
sha=lambda p:hashlib.sha256(open(p,'rb').read()).hexdigest()
used={};bad=0;n=0
for a in A['answers']:
    for e in a['evidence']:
        n+=1; f=e['file'].split('/')[-1]; t=V.norm(open(box+f,encoding='utf-8').read())
        ok=V.norm(e['excerpt']) in t
        if not ok: bad+=1; print('없음',a['question'],f,e['excerpt'][:140])
        used[f]=sha(box+f)
print('인용문',n,'본문에 없음',bad)
tr=glob.glob('/root/.claude/projects/*cl-blind*/*.jsonl')
paths=set()
for p in tr:
    for l in open(p):
        for m in re.findall(r'"(?:file_path|path|pattern)":\s*"([^"]+)"',l): paths.add(m)
hits=[x for x in paths if x.startswith('/') and 'cl_blind/box' not in x]
print('폴더 밖 접근',hits, '경로 수',len(paths))
u=json.load(open('build/p15/cl_blind_answer.usage.json'))
json.dump({"schema":"ike.blind.v4","instrument":"clarinet","profile_id":"profile.clarinet.bb_soprano","date":"2026-12-23","questions_sha256":sha('docs/ike/clarinet/blind_questions.json'),
 "files":used,"files_note":"세션에 준 파일의 해시. 주소와 출처 그룹은 source_pool.json. 폴더에 넣은 파일은 모두 43개다",
 "answers":A['answers'],"wanted_urls":A.get('wanted_urls',[]),
 "independence":{"level":"full","checked_by":"본 조사 세션","how":"저장소와 웹을 볼 수 없는 별도 폴더에서 읽기 도구(Read, Grep, Glob)만 주었다. 지시가 아니라 권한으로 막았다","tool_calls":u['tool_uses'],"outside_folder_hits":len(hits),
  "limits":"같은 모델이다. 읽을 자료는 본 조사 세션이 골랐다(본문을 보기 전에 목록을 커밋했다). 본 조사 세션은 이 세션이 도는 동안 같은 자료를 읽기 시작했다. 질문과 자료 묶음은 그 전에 정해져 있었다","session_output_sha256":sha('build/p15/cl_blind_answer.json'),"usage":u}},
 open('docs/ike/clarinet/blind.json','w'),ensure_ascii=False,indent=1)
