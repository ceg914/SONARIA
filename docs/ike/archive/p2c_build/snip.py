# ike_snippets.windows를 그대로 쓰고, 한 단체에서 질문마다 세 곳까지만 뽑는다(커밋한 조건)
import json,re,sys,shutil
from pathlib import Path
sys.path.insert(0,'docs/ike/tools'); from ike_snippets import windows
pool=json.load(open('docs/ike/common/piano_source_pool.json'))['given']; O=Path('build/ike_p2c')
T={s['stem']:re.sub(r'\s+',' ',(O/'txt'/f"{s['stem']}.txt").read_text().replace('\u00a0',' ')).strip() for s in pool}; GR={s['stem']:s['origin_group'] for s in pool}
for n in('piano','grand_piano'):
    q=json.load(open(f'docs/ike/{n}/blind_questions.json')); c=q['snippets']; out=['# 발췌 묶음','질문마다 정해 둔 낱말로 찾은 곳이다. 파일 이름이 출처다. 더 필요하면 texts/에서 Grep으로 찾는다.'];log={}
    for x in q['questions']:
        P=[re.compile(w,re.I) for w in x['words']]; H=[(-w[2],k,w) for k,t in T.items() for w in windows(t,P,c['before'],c['after'])]
        G={}
        for s,k,w in sorted(H,key=lambda h:(h[0],h[1],h[2][0])): G.setdefault(GR[k],[]).append((k,w))
        pick=[]; 
        for r in range(c['per_group']):
            for g in sorted(G,key=lambda g:-(G[g][r][1][2] if len(G[g])>r else 0)):
                if len(G[g])>r and len(pick)<c['per_question']: pick.append(G[g][r])
        out+=['',f"## {x['id']} {x['ask']}"]+[f"[{k}] …{T[k][a:min(b,a+960)]}…" for k,(a,b,_) in sorted(pick)]
        log[x['id']]=dict(found=len(H),given=len(pick),groups={g:len(v) for g,v in G.items()},given_files=sorted({k for k,_ in pick}))
    s='\n'.join(out); (O/f'{n}_snip.md').write_text(s); json.dump(dict(schema='ike.snippet_log.v1',files_searched=len(T),chars_given=len(s),by_question=log),open(f'docs/ike/{n}/blind_snippet_log.json','w'),ensure_ascii=False,indent=1); print(n,len(s))
    b=O/f'in_{n}'; shutil.rmtree(b,ignore_errors=True); (b/'texts').mkdir(parents=True)
    for s in pool: (b/'texts'/f"{s['stem']}.txt").write_text(T[s['stem']] if 0 else re.sub(r'(?<=[.!?]) ','\n',T[s['stem']]))
    shutil.copy(O/f'{n}_snip.md',b/'snippets.md'); shutil.copy(f'docs/ike/{n}/blind_questions.json',b/'blind_questions.json')
    who='piano|grand|upright|both|model|other'
    (Path('docs/ike/prompts')/f'blind_{n}.txt').write_text(f'''`blind_questions.json`의 질문에 답한다. 다른 사람이 같은 악기를 조사하지만 너는 그 결과를 볼 수 없다. 둘을 견주려고 따로 묻는 것이다.

- `snippets.md`를 먼저 읽는다. 질문마다 정해 둔 낱말로 뽑은 발췌다. 파일 이름의 앞부분이 단체다: kth, fpp(Fundamentals of Piano Practice), pb(Piano Buyer), eu(Euphonics), yam(Yamaha), tor, st(Stevens), phil, intmus, wiki(백과).
- 발췌만으로 답할 수 없거나 반대되는 말이 있을 것 같을 때만 `texts/`를 Grep으로 찾는다. 줄은 문장 단위다. 한 번에 앞뒤 1줄, 결과 20줄까지만 본다(head_limit 20). 본문을 통째로 열지 않는다. Grep은 모두 12번까지 쓴다. 한 번에 여러 개를 함께 부른다.
- 규칙은 질문 파일의 rules를 따른다.
- 인용문은 글자 그대로 한 문장 안팎으로 옮긴다. 줄임표로 잇지 않는다. 질문 하나에 근거 2~4개. 서로 다른 단체를 먼저 고른다. 백과가 아닌 단체를 앞에 둔다.
- 답은 짧게 쓴다.

답 형식(JSON 하나)
{{"answers": [{{"question": "{'P' if n=='piano' else 'D'}01", "status": "answered|partial|not_found", "answer": "", "evidence": [{{"file": "", "excerpt": "", "about": "{who}", "nature": "fact|convention|limit", "note": ""}}], "conflicts": "", "not_directly_stated": ""}}], "extra_searches": ["더 찾아본 낱말"], "wanted": ["더 보고 싶은 자료와 이유"]}}
''')
