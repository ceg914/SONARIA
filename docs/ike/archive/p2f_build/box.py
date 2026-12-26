import json,sys,shutil,subprocess
from pathlib import Path
sys.path.insert(0,'docs/ike/tools'); import ike_box; ike_box.TEXTS=Path('build/ike_bass/txt')
OUT=Path('build/ike_sessions/p2f_cmp_in'); shutil.rmtree(OUT,ignore_errors=True); OUT.mkdir(parents=True); B='docs/ike/double_bass/'
def cut(d,*ks): return {k:d[k] for k in ks if k in d}
d=json.load(open(B+'research.json')); rules=json.load(open(B+'composition_rules.json')); only={c['id'] for c in d['claims'] if c['verdict']!='held'}; pc=json.load(open(B+'patch/patch_claims.json'))
for s in d['sources']:
    c=Path('build/ike_bass/txt')/f"{s.get('cache_stem','')}.txt"
x='\n\n# 보류 주장(문장, 까닭, 가진 인용문)\n'+'\n'.join(f"{c['id']} {c['scope'][:30]} | {c['statement']} — {c['hold_reason']}: {c['needed']} | "+' / '.join(f"{e['source_id'][4:]}({e['supports']}): {e['excerpt'][:170]}" for e in c['evidence']) for c in d['claims'] if c['verdict']=='held')
x+='\n\n# 음원·엔진 주장(측정값은 measurements.json)\n'+'\n'.join(f"{c['id']}: {c['statement']} | 한계: {c['limits']}" for c in pc['claims'])
x+='\n\n# 음원 규칙(모두 advisory)\n'+'\n'.join(f"{r['id']}: {r['rule']} | 근거 {r['claims']} | 할 일: {r['ai_action']} | {r.get('note','')}" for r in rules['patch_rules']['rules'])
x+='\n\n# 규칙으로 쓰지 않는 것\n'+'\n'.join(f"{u['topic']}: {u['why']} | 물으면: {u['if_user_asks']}" for u in rules['unconfirmed'])+'\n\n# 규칙 전체에 걸리는 말\n'+json.dumps(rules['defaults'],ensure_ascii=False)
x+='\n\n# 블라인드 답(다른 세션이 주장을 보지 않고 쓴 것)\n'+'\n'.join(f"{a['question']}: {a['answer'][:220]} | 상충: {a['conflicts'][:120]}" for a in json.load(open(B+'blind.json'))['answers'])
cb=json.load(open('docs/ike/common/bowed_strings.json'))
x+='\n\n# 찰현악기 공통 후보 14개(더블베이스 칸만 이번에 정했다)\n'+'\n'.join(f"{c['id']}: {c['statement']} | 바이올린 {c['status']['violin']}, 비올라 {c['status']['viola']}, 첼로 {c['status']['cello']}, 더블베이스 {c['status']['double_bass']} | 근거 {c['confirmed_on']['double_bass'] or c['held_on']['double_bass']} | {c['why_double_bass']} | 공통 {c['common']}" for c in cb['candidates'])
t=OUT/'t'; ike_box.build(d,t,only,(),{'rules':[cut(r,'id','rule','enforcement','claims','ai_action','nature','note','setting') for r in rules['rules']]},x,90); shutil.move(t/'packet.md',OUT/'packet.md'); shutil.move(t/'texts',OUT/'texts') if (t/'texts').exists() else None; shutil.rmtree(t)
M={}
def summ(p,KS):
    r=p['render_checks']; k=lambda c:r[c]['by_keyswitch'][KS]
    return dict(pitch=cut(k('PE-02'),'median_cents','worst_abs_cents')|{'methods_disagree_keys':list(k('PE-02')['methods_disagree'])},cents={a:v for a,v in p['per_key'][KS]['cents'].items() if abs(v if not isinstance(v,list) else v[0])>19},velocity={a:cut(v,'worst_drop_db','layer_step_db') for a,v in k('PE-04')['keys'].items()},onset=cut(k('PE-05'),'median_t10_ms_vel100','range_ms_vel100'),neighbour=k('PE-09')['worst_adjacent_db'],max_sustain_s={a:v.get('max_sustain_s') for a,v in k('PE-07')['keys'].items()})
p=json.load(open(B+'patch/vsco_ks.json')); M['VSCO']=dict(zone=p['file_checks']['PF-02']['union'],labels=[a['label'] for a in p['articulations']],by_keyswitch={k:summ(p,k) for k in('84','85','86','87','88')})
for n in('BassSoloSustain','BassSoloPizzicato','BassesSustain','BassesPizzicato','BassesTremolo'):
    p=json.load(open(B+f'patch/{n}.json')); M[n]=dict(zone=p['file_checks']['PF-02']['union'],**summ(p,'None'))
for n in('SusNV','SusVB','Trem','BassSoloSustain','BassesSustain','FluidR3_GM','TimGM6mb'):
    b=json.load(open(B+f'patch/bp_{n}.json'))['tests']; M['bp_'+n]=dict(timbre_ratio_120_vs_20=[v['ratio'] for v in b['BP-01']['keys'].values()],sustain=b['BP-03']['result'],cc_drop={c:[v['drop_db'] for v in b['BP-02'][c]['keys'].values()] for c in b['BP-02'] if c.startswith('CC')},legato=str(b['BP-05'].get('result',''))[:80])
M['vibrato']={n:json.load(open(B+f'patch/vib_{n}.json'))['summary'] for n in('SusNV','SusVB')}
M['pitch_by_recording']={k:dict(counts=v['counts'],not_pass=[[r['sample'][-24:],r['note'],r['pe02_cents'],r['yin_cents'],r['verdict'][:22]] for r in v['rows'] if r['verdict']!='PASS']) for k,v in json.load(open(B+'patch/pitch_judge.json'))['patches'].items()}
(OUT/'measurements.json').write_text(json.dumps(M,ensure_ascii=False))
for c in d['claims']: c['review']={'state':'reviewed','wording_rev':c['wording_rev'],'verdict':'agree','ref':'예상본','blind':{'question':'Q','match':'same','ref':'예상본'}}
a,q=OUT/'tmp.json',OUT/'rel.json'; a.write_text(json.dumps(d,ensure_ascii=False)); subprocess.run([sys.executable,'docs/ike/tools/ike_release.py',str(a),str(q)],check=True); a.unlink(); z=json.loads(q.read_text()); q.write_text(json.dumps({'application':z.get('application',z)},ensure_ascii=False))
print({p.name:p.stat().st_size for p in OUT.iterdir()},len(list((OUT/'texts').iterdir())) if (OUT/'texts').exists() else '본문 없음')
