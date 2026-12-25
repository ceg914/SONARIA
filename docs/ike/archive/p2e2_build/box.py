import json,sys,shutil,subprocess
from pathlib import Path
sys.path.insert(0,'docs/ike/tools'); import ike_box
OUT=Path('build/ike_sessions/p2e2_cmp_in'); shutil.rmtree(OUT,ignore_errors=True); (OUT/'texts').mkdir(parents=True); M={}
def cut(d,*ks): return {k:d[k] for k in ks if k in d}
for i in('trombone','tuba'):
    B=f'docs/ike/{i}/'; t=OUT/i; d=json.load(open(B+'research.json')); rules=json.load(open(B+'composition_rules.json')); only={c['id'] for c in d['claims'] if c['verdict']!='held'}
    x='\n\n# 보류 주장(문장, 까닭, 가진 인용문)\n'+'\n'.join(f"{c['id']} {c['scope']} | {c['statement']} — {c['hold_reason']}: {c['needed']} | "+' / '.join(f"{e['source_id'][4:]}({e['supports']}): {e['excerpt'][:150]}" for e in c['evidence']) for c in d['claims'] if c['id'] not in only)
    pc=json.load(open(B+'patch/patch_claims.json'))
    x+='\n\n# 음원·엔진 주장(측정값은 measurements.json)\n'+'\n'.join(f"{c['id']}: {c['statement']} | 한계: {c['limits']}" for c in pc['claims'])+'\n\n# 음원 규칙\n'+'\n'.join(f"{r['id']}: {r['rule']} | 근거 {r['claims']} | 할 일: {r['ai_action']}" for r in rules['patch_rules']['rules'])
    x+='\n\n# 규칙으로 쓰지 않는 것\n'+'\n'.join(f"{u['topic']}: {u['why']}" for u in rules['unconfirmed'])+'\n\n# 규칙 전체에 걸리는 말\n'+json.dumps(rules['defaults'],ensure_ascii=False)
    x+='\n\n# 블라인드 답(다른 세션이 주장을 보지 않고 쓴 것)\n'+'\n'.join(f"{a['question']}: {a['answer'][:230]} | 상충: {a['conflicts'][:120]}" for a in json.load(open(B+'blind.json'))['answers'])
    ike_box.build(d,t,only,(),{'rules':[cut(r,'id','rule','enforcement','claims','ai_action','nature','note','setting') for r in rules['rules']]},x,90)
    shutil.move(t/'packet.md',OUT/f'packet_{i}.md'); [shutil.copy(p,OUT/'texts') for p in (t/'texts').iterdir()]; shutil.rmtree(t)
    for n in ('tb_sus','tb_vib','tb_stac') if i=='trombone' else ('tu_sus','tu_stac','tu_ks'):
        p=json.load(open(B+f'patch/{n}.json')); f,r=p['file_checks'],p['render_checks']; KS='84' if n=='tu_ks' else 'None'; k=lambda c:r[c]['by_keyswitch'][KS]; b=json.load(open(B+f"patch/bp_{n.replace('tu_ks','tu_sus')}.json"))['tests']
        M[n]=dict(file=p['patch'],zone=f['PF-02']['union'],keyswitch=[f['PF-03'].get('keyswitch_zone'),f['PF-03'].get('default')],labels=[a['label'] for a in p['articulations']],variants=dict(random=f['PF-05']['random'],round_robin=f['PF-05'].get('round_robin')),distinct_waveforms=k('PE-08').get('distinct_waveforms'),loops=f['PF-06']['looping_regions'],roots=f['PF-11']['by_keyswitch'][KS],
         pitch=cut(k('PE-02'),'median_cents','worst_abs_cents','keys_judged','short_note_keys','short_worst_abs_cents','over_20')|{'methods_disagree_keys':list(k('PE-02')['methods_disagree'])},velocity={a:cut(v,'worst_drop_db','layer_step_db') for a,v in k('PE-04')['keys'].items()},
         onset=cut(k('PE-05'),'median_t10_ms_vel100','median_t10_ms_vel40','range_ms_vel100'),neighbour=cut(k('PE-09'),'worst_adjacent_db','over_4db'),max_sustain_s={a:v['max_sustain_s'] for a,v in k('PE-07')['keys'].items()},
         timbre_ratio_120_vs_20={a:v['ratio'] for a,v in b['BP-01']['keys'].items()},cents={k2:v for k2,v in p['per_key'][KS]['cents'].items() if abs(v)>19},cc_drop_db={c:[v['drop_db'] for v in b['BP-02'][c]['keys'].values()] for c in('CC11','CC7','CC1') if c in b['BP-02']},held_to_minus20db_s=[v['to_minus20db_s'] for v in b['BP-03']['keys'].values()],legato=b['BP-05']['result'],
         vibrato=json.load(open(B+f'patch/{n}_vib.json'))['summary'] if Path(B+f'patch/{n}_vib.json').exists() else None,random_gap_silent=sum(g['silent'] for g in json.load(open(B+f'patch/{n}_gap.json'))['gaps']))
    for p in sorted(Path(B+'patch').glob('bp_*_[56]?.json')):
        q=json.load(open(p)); b=q['tests']; M[p.stem[3:]]=dict(preset=q['preset'],timbre_ratio=[v['ratio'] for v in b['BP-01']['keys'].values()],sustain=b['BP-03']['result'],waveforms=list(b['BP-09']['waveforms'].values()))
    for c in d['claims']: c['review']={'state':'reviewed','wording_rev':c['wording_rev'],'verdict':'agree','ref':'예상본','blind':{'question':'Q','match':'same','ref':'예상본'}}
    a,q=OUT/'tmp.json',OUT/f'{i}_rel.json'; a.write_text(json.dumps(d,ensure_ascii=False)); subprocess.run([sys.executable,'docs/ike/tools/ike_release.py',str(a),str(q)],check=True,capture_output=True); a.unlink(); z=json.loads(q.read_text()); q.write_text(json.dumps(z['application'],ensure_ascii=False)); print(i,len(only))
(OUT/'common.md').write_text('\n'.join(f"{c['id']}: {c['statement']} | 근거 {c['claims']} | {c['status']} | 공통 {c['common']}: {c['why']} | 주의: {c['watch']}" for c in json.load(open('docs/ike/common/brass.json'))['candidates']))
(OUT/'measurements.json').write_text(json.dumps(M,ensure_ascii=False)); print({p.name:p.stat().st_size for p in OUT.iterdir()})
