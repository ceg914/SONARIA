import json,re,hashlib,sys,glob
sys.path.insert(0,'docs/ike/tools'); import ike_validate as V
sha=lambda p:hashlib.sha256(open(p,'rb').read()).hexdigest(); box='build/ike_brass2/txt/'
for i,pid in(('trombone','profile.trombone.tenor_no_f_attachment'),('tuba','profile.tuba.orchestral_key_undecided')):
    A=json.load(open(f'build/ike_brass2/blind_{i}.json')); bad=[];n=0
    for a in A['answers']:
        for e in a['evidence']:
            n+=1; f=e['file'].split('/')[-1]; f=f if f.endswith('.txt') else f+'.txt'; e['file']=f
            if V.norm(e['excerpt']) not in V.norm(open(box+f,encoding='utf-8').read()): bad.append((a['question'],f,e['excerpt'][:90])); e['quote_check']='본문에 그대로 없음'
    paths={m for p in glob.glob(f"/root/.claude/projects/*p2e2-blind-{i}*/*.jsonl") for l in open(p) for m in re.findall(r'"(?:file_path|path)":\s*"([^"]+)"',l)}
    out=[x for x in paths if x.startswith('/') and f'p2e2_blind_{i}' not in x]
    u=json.load(open(f'build/ike_brass2/blind_{i}.usage.json')); print(i,'인용문',n,'본문에 없음',bad,'본 경로',len(paths),'폴더 밖',out)
    d={"schema":"ike.blind.v4","instrument":i,"profile_id":pid,"date":"2026-12-25","questions_sha256":sha(f'docs/ike/{i}/blind_questions.json'),"files":{f:sha(box+f) for f in sorted({e['file'] for a in A['answers'] for e in a['evidence']})},"independence":{"level":"full","how":"ike_session.py. 질문, 정해 둔 낱말로 뽑은 발췌, 본문만 든 폴더에서 읽기 도구만으로 답했다","paths_outside_box":out,"quotes_not_verbatim":len(bad)},"usage":u,**A}
    json.dump(d,open(f'docs/ike/{i}/blind.json','w'),ensure_ascii=False,indent=1)
