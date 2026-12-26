import json,sys,glob,re
sys.path.insert(0,'docs/ike/tools');import ike_rule_check as K
out=[]
for f in sorted(glob.glob('docs/ike/*/composition_rules.json')):
  i=f.split('/')[2]
  if i=='double_bass':continue
  r=json.load(open(f));p=f'docs/ike/{i}/research.json'
  try:d=json.load(open(p))
  except FileNotFoundError:
    p=next(iter(glob.glob(f'docs/ike/{i}/claims*.json')),None)
    if not p: out.append(dict(instrument=i,note='주장 파일 없음'));continue
    d=json.load(open(p))
  C={c['id']:c for c in d['claims']};S={s['source_id']:s for s in d.get('sources',[])}
  a=dict(instrument=i,rules=len(r['rules']),hard=0,missing_claim=[],held_forced=[],conditional_cited=[],single_group=[],name_missing=[])
  for x in r['rules']:
    a['hard']+=x['enforcement']=='hard';said=x['rule']+' '+(x.get('note') or '')
    for c in x.get('claims',[]):
      if c not in C:a['missing_claim'].append([x['id'],c]);continue
      q=C[c]
      if q['verdict'] in('held','rejected') and x['enforcement'] in('hard','conditional'):a['held_forced'].append([x['id'],c])
      if q['verdict']=='conditional':a['conditional_cited'].append([x['id'],c])
      g={S[e['source_id']]['origin_group'] for e in q['evidence'] if e.get('supports')=='yes' and e.get('source_id') in S and S[e['source_id']]['kind']!='tertiary'}
      if len(g)==1:a['single_group'].append([x['id'],c])
      for ns in K.NAMES.values():
        if any(re.search(rf'{n}(?:은|는|이|가|만|의|도)',q['statement']) for n in ns) and not any(n in said for n in ns):a['name_missing'].append([x['id'],c,ns[0]])
  out.append(a)
json.dump(dict(schema='ike.rule_impact.v1',note='읽기 전용. 규칙 파일을 바꾸지 않았다. 수는 읽어서 볼 후보이고 오류의 수가 아니다. 다른 파일(공통 주장)에 있는 근거는 missing_claim에 잡힌다',instruments=out),open('docs/ike/p2f1/rule_impact_other_instruments.json','w'),ensure_ascii=False,indent=1)
for a in out: print(a['instrument'],{k:(len(v) if isinstance(v,list) else v) for k,v in a.items() if k!='instrument'},a.get('held_forced'))
