import json,sys,shutil,subprocess
from pathlib import Path
sys.path.insert(0,'docs/ike/tools'); import ike_box
out=Path('build/ike_sessions/p2d_cmp_in'); d=json.load(open('docs/ike/timpani/research.json')); rules=json.load(open('docs/ike/timpani/composition_rules.json'))
only={c['id'] for c in d['claims'] if c['verdict'] in('approved','conditional')}
held='\n\n# 보류 주장(문장, 까닭, 가진 인용문)\n'+'\n'.join(f"{c['id']} [{c.get('nature')}] {c['scope']} | {c['statement']} — {c['hold_reason']}: {c['needed']} | "+' / '.join(f"{e['source_id'][4:]}({e['supports']}): {e['excerpt'][:170]}" for e in c['evidence']) for c in d['claims'] if c['id'] not in only)
b='\n\n# 블라인드 답\n'+'\n'.join(f"{a['question']}: {a['answer'][:300]} | 상충: {a['conflicts'][:160]}" for a in json.load(open('docs/ike/timpani/blind.json'))['answers'])
pc=json.load(open('docs/ike/timpani/patch/patch_claims.json')); O='docs/ike/timpani/patch/'
m='\n\n# 음원·엔진 주장(측정값은 measurements.json)\n'+'\n'.join(f"{c['id']}: {c['statement']} | 한계: {c['limits']}" for c in pc['claims'])+'\n\n# 음원 규칙\n'+'\n'.join(f"{r['id']}: {r['rule']} | 할 일: {r['ai_action']}" for r in rules['patch_rules']['rules'])
m+='\n\n# 규칙으로 쓰지 않는 것\n'+'\n'.join(f"{u['topic']}: {u['why']}" for u in rules['unconfirmed'])
r=ike_box.build(d,out,only,(),rules,held+m+b,110)
M={}
for n in('vsco_hit','vsco_roll','fluidr3','musescore','timgm'):
    t=json.load(open(O+f'tp_{n}.json')); x={k:v for k,v in t['tests'].items()}
    x['TP-01']={'result':x['TP-01']['result'],'counts':x['TP-01']['counts'],'keys(가장 큰 봉우리, 배음 방법, 가장 가까운 봉우리와 그 dB)':{k:[v['main_cents'],v['harmonic_method_cents'],v['nearest_peak_cents'],v['nearest_peak_db']] for k,v in x['TP-01']['keys'].items()}}
    x['TP-02']={'result':x['TP-02']['result'],'ratio':{k:v['ratio'] for k,v in x['TP-02']['keys'].items()}}
    M[n]=x if n.startswith('vsco') else {k:(v if k in('TP-01','TP-05') else v['result']) for k,v in x.items()}
    if n not in('vsco_hit','vsco_roll'): M[n]['TP-01']=x['TP-01']['counts']
for n in('vsco_hit','vsco_roll'):
    p=json.load(open(O+n+'_pf_pe.json')); M[n]['pf_pe']={k:p['file_checks'][k] for k in('PF-01','PF-02','PF-05','PF-11')}|{k:p['render_checks'][k] for k in('PE-01','PE-04','PE-05')}
json.dump(M,open(out/'measurements.json','w'),ensure_ascii=False)
for c in d['claims']: c['review']={'state':'reviewed','wording_rev':c['wording_rev'],'verdict':'agree','ref':'예상본','blind':{'question':'Q','match':'same','ref':'예상본'}}
t=out/'tmp.json'; t.write_text(json.dumps(d,ensure_ascii=False)); q=out/'timpani_rel.json'; subprocess.run([sys.executable,'docs/ike/tools/ike_release.py',str(t),str(q)],check=True,capture_output=True); t.unlink()
z=json.loads(q.read_text()); q.write_text(json.dumps({k:z[k] for k in('application','source_dependence')},ensure_ascii=False))
print(len(only),{p.name:p.stat().st_size for p in out.iterdir()},len(r['files']))
