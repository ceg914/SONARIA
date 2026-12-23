import json,re,hashlib,sys,glob
sys.path.insert(0,'docs/ike/tools'); import ike_validate as V
A=json.load(open('build/ike_p2a/blind_answer.json')); box='build/ike_violin/txt/'; W='build/ike_sessions/vn_blind_in/'
sha=lambda p:hashlib.sha256(open(p,'rb').read()).hexdigest()
bad=[];n=0
for a in A['answers']:
    for e in a['evidence']:
        n+=1; f=e['file'].split('/')[-1]; f=f if f.endswith('.txt') else f+'.txt'; e['file']=f
        if V.norm(e['excerpt']) not in V.norm(open(box+f,encoding='utf-8').read()): bad.append((a['question'],f,e['excerpt'][:100])); e['quote_check']='본문에 그대로 없음'
print('인용문',n,'본문에 없음',len(bad)); [print(b) for b in bad]
paths=set(); rd=[]
for p in glob.glob('/root/.claude/projects/*vn-blind-box*/*.jsonl'):
    for l in open(p):
        for m in re.findall(r'"(?:file_path|path|pattern)":\s*"([^"]+)"',l): paths.add(m)
        for m in re.findall(r'"name":"(Read|Grep|Glob)","input":(\{[^}]*\})',l): rd.append(m)
hits=[x for x in paths if x.startswith('/') and 'vn_blind/box' not in x]
from collections import Counter
print('폴더 밖',hits,Counter(m[0] for m in rd),[m[1][:110] for m in rd if m[0]=='Read'])
u=json.load(open('build/ike_p2a/blind_answer.usage.json'))
json.dump({"schema":"ike.blind.v4","instrument":"violin","profile_id":"profile.violin.modern_acoustic","date":"2026-12-23","questions_sha256":sha('docs/ike/violin/blind_questions.json'),
"files":{f:sha(box+f) for f in sorted({e['file'] for a in A['answers'] for e in a['evidence']})},"files_note":"근거로 쓴 본문의 해시. 준 자료는 source_pool.json의 61개와 발췌 묶음이다","snippets_sha256":sha(W+'snippets.md'),
"answers":A['answers'],"extra_searches":A.get('extra_searches',[]),"wanted":A.get('wanted',[]),
"independence":{"level":"full","checked_by":"본 조사 세션","how":"저장소와 웹을 볼 수 없는 별도 폴더에서 읽기 도구(Read, Grep, Glob)만 주었다. 발췌는 조사 전에 커밋한 낱말로 도구가 뽑았다. 본 세션은 이 답을 커밋할 때까지 본문을 읽지 않았다","tool_calls":u['tool_uses'],"outside_folder_hits":len(hits),"limits":"같은 모델이다. 자료와 낱말은 본 세션이 골랐다","session_output_sha256":sha('build/ike_p2a/blind_answer.json'),"usage":u}},open('docs/ike/violin/blind.json','w'),ensure_ascii=False,indent=1)
