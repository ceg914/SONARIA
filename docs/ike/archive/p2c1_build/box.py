import json,shutil,sys
from pathlib import Path
sys.path.insert(0,'docs/ike/tools'); import ike_box
ike_box.TEXTS=Path('build/ike_p2c/txt'); out=Path('build/ike_sessions/p2c1_in')
d=json.load(open('docs/ike/piano/research.json')); d['revision']='-'
held='\n\n# 보류 주장\n'
for c in d['claims']:
    if c['verdict']=='held': held+=f"\n## {c['id']} [{c['tier']}, {c['nature']}] {c['statement']}\n보류 까닭: {c['hold_reason']} / 필요한 것: {c.get('needed')}\n"+''.join(f"- {e['source_id']} ({e['supports']}) ⟦{e['excerpt']}⟧\n" for e in c['evidence'])
V=json.load(open('docs/ike/schema/ike_voice_states.json')); al={c['id']:c for i,f in(('flute','claims'),('harp','research'),('clarinet','research'),('violin','research'),('viola','research'),('cello','research'),('piano','research')) for c in json.load(open(f'docs/ike/{i}/{f}.json'))['claims']}
import re
v='\n\n# 동시 발음 상태 선언\n상태의 뜻: '+json.dumps(V['texture'],ensure_ascii=False)+'\n'
for i,s in V['instruments'].items():
    ids=sorted(set(re.findall(r'[A-Z]{3}-I-\d{3}',json.dumps(s)))); v+=f"\n- {i}: {json.dumps(s,ensure_ascii=False)}\n"+''.join(f"  - {k} [{al[k]['verdict']}] {al[k]['statement']} | 조건 {al[k]['conditions']}\n" for k in ids)
only={c['id'] for c in d['claims'] if c['verdict']!='held'}
ike_box.build(d,out,only,extra=held+v,n=110)
stems={s['source_id']:s['cache_stem'] for s in d['sources']}
for s in d['sources']: shutil.copy(f"build/ike_p2c/txt/{s['cache_stem']}.txt",out/'texts')
p=(out/'packet.md').read_text().replace(' (판 -)',''); (out/'packet.md').write_text(p); print(len(only),len(p),[w for w in('38.1','14.3','재검토','비교 검토','수정 비율','2차') if w in p])
