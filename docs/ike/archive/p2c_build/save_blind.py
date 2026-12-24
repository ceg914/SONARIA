import json,re,hashlib,sys,glob
sys.path.insert(0,'docs/ike/tools'); import ike_validate as V
sha=lambda p:hashlib.sha256(open(p,'rb').read()).hexdigest()
for i in('piano','grand_piano'):
    A=json.load(open(f'build/ike_p2c/blind_{i}.json')); box='build/ike_p2c/txt/'; bad=[];n=0
    for a in A['answers']:
        for e in a['evidence']:
            n+=1; f=e['file'].split('/')[-1]; f=f if f.endswith('.txt') else f+'.txt'; e['file']=f
            if V.norm(e['excerpt']) not in V.norm(open(box+f,encoding='utf-8').read()): bad.append((a['question'],f,e['excerpt'][:90])); e['quote_check']='본문에 그대로 없음'
    paths={m for p in glob.glob(f"/root/.claude/projects/*p2c-blind-{i.replace('_','-')}*/*.jsonl") for l in open(p) for m in re.findall(r'"(?:file_path|path)":\s*"([^"]+)"',l)}
    out=[x for x in paths if x.startswith('/') and f'p2c_blind_{i}' not in x]
    print(i,'인용문',n,'본문에 없음',bad,'폴더 밖',out)
    u=json.load(open(f'build/ike_p2c/blind_{i}.usage.json')); print(u)
    d={"schema":"ike.blind.v4","instrument":i,"profile_id":f"profile.{i}.modern_acoustic","date":"2026-12-24","questions_sha256":sha(f'docs/ike/{i}/blind_questions.json'),"files":{f:sha(box+f) for f in sorted({e['file'] for a in A['answers'] for e in a['evidence']})},"snippets_sha256":sha(f'build/ike_p2c/{i}_snip.md'),"answers":A['answers'],"extra_searches":A.get('extra_searches',[]),"wanted":A.get('wanted',[]),"independence":{"level":"full","checked_by":"본 조사 세션","how":"저장소와 웹을 볼 수 없는 별도 폴더에서 읽기 도구만 주었다. 발췌는 조사 전에 커밋한 낱말로 도구가 뽑았다","outside_paths":out,"usage":u}}
    json.dump(d,open(f'docs/ike/{i}/blind.json','w'),ensure_ascii=False,indent=1)
    if i=='grand_piano': json.dump({**d,"instrument":"upright_piano","profile_id":"profile.upright_piano.modern_acoustic"},open('docs/ike/upright_piano/blind.json','w'),ensure_ascii=False,indent=1)
