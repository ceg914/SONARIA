import json,sys,copy,shutil,subprocess
from pathlib import Path
sys.path.insert(0,'docs/ike/tools'); import ike_box
out=Path('build/ike_sessions/p2c_cmp_in'); shutil.rmtree(out,ignore_errors=True); out.mkdir(parents=True)
I=('piano','grand_piano','upright_piano')
for i in I:
    d=json.load(open(f'docs/ike/{i}/research.json'))
    only={c['id'] for c in d['claims'] if c['verdict'] in('approved','conditional')}
    rules=json.load(open(f'docs/ike/{i}/composition_rules.json'))
    held='\n\n# 보류 주장(한 줄씩)\n'+'\n'.join(f"{c['id']} [{c.get('nature')}] {c['statement']} — {c.get('hold_reason') or ''} | 가진 근거: {', '.join(e['source_id'] for e in c['evidence'])}" for c in d['claims'] if c['id'] not in only)
    bl=json.load(open(f'docs/ike/{i}/blind.json')); A=bl.get('answers',bl)
    A=A.items() if isinstance(A,dict) else [(a.get('id'),a) for a in A]
    b='\n\n# 블라인드 답\n'+'\n'.join(f"{k}: {str(a.get('answer') or a.get('value'))[:260]}" for k,a in A)
    r=ike_box.build(d,out/i,only,(),rules,held+b,110)
    print(i,len(only),len((out/i/'packet.md').read_text()),len(r['files']))
for i in I:
    d=json.load(open(f'docs/ike/{i}/research.json'))
    for c in d['claims']: c['review']={'state':'reviewed','wording_rev':c['wording_rev'],'verdict':'agree','ref':'예상본','blind':{'question':'Q','match':'same','ref':'예상본'}}
    p=out/f'{i}_tmp.json'; p.write_text(json.dumps(d,ensure_ascii=False)); q=out/f'{i}_rel.json'
    x=subprocess.run([sys.executable,'docs/ike/tools/ike_release.py',str(p),str(q)],capture_output=True,text=True); p.unlink()
    if q.exists(): z=json.loads(q.read_text()); q.write_text(json.dumps({k:z[k] for k in('application','source_dependence')},ensure_ascii=False))
    print(x.stdout[-300:],x.stderr[-300:],q.exists() and len(q.read_text()))
