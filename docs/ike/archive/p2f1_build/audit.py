import json,re,sys
sys.path.insert(0,'docs/ike/tools');import ike_validate as V, ike_release
D={i:json.load(open(f'docs/ike/{i}/research.json')) for i in ['violin','viola','cello','double_bass']}
IND,RE,DEP,UNK='독립 근거 확인','동일 자료 재인용','출처 종속 가능성','판단 불가'
SRC5='두 페이지에 8낱말 넘는 같은 문자열이 없음. 음역·구성 표의 값이 같은 것은 유사성으로 세지 않음'
# 주장: (상태, 이유, 하나로 셀 단체쌍)
M={
'VLN-I-005':(IND,SRC5),'VLN-I-006':(IND,SRC5),'VLN-I-011':(IND,SRC5),'VLN-I-012':(IND,SRC5),
'VLN-I-031':(IND,'Stevens는 활의 무게(무거움·가벼움), Hugill은 소리의 크기와 효과를 말함. 겹치는 문자열 2낱말'),
'VLN-I-035':(DEP,'"in a single bow, without breaks" 6낱말이 같음. Stevens의 뒷부분 11낱말은 위키백과(Violin technique)와 같음'),
'VLN-I-039':(DEP,'Hugill과는 2낱말만 겹침. Stevens의 바로 이어지는 문장이 위키백과와 6낱말 같음. Stevens를 위키백과 쪽으로 셈'),
'VLN-I-041':(IND,'Stevens는 음 뒤쪽의 침묵을 말하고 Hugill은 짧은 음과 활 바꿈을 말함'),
'VLN-I-050':(RE,'Hugill과는 다름. Stevens의 14낱말이 위키백과와 같음. Stevens를 위키백과로 셈'),
'VLN-I-051':(UNK,'문장은 다르지만 뜻이 같고, 같은 페이지의 바로 옆 항목(트릴, 정량 트레몰로)이 Hugill과 그대로 같음. 따로 쓴 것인지 알 수 없음'),
'VLN-I-054':(IND,'Stevens는 손가락 번호를 말하고 Hugill은 나는 음을 말함. 다른 Stevens 페이지(03a)는 겹침이 없음. 위키백과와 겹치는 5낱말은 "with the first finger and"로 내용이 아님'),
'VLN-I-055':(IND,'Stevens(03a)만 드묾과 위험을 말함. 페이지에 겹침 없음'),
'VLN-I-056':(IND,'Hugill은 음높이, Stevens는 손가락의 움직임을 말함'),
'VLN-I-059':(UNK,'battuto와 tratto의 풀이가 같은 내용이고 두 페이지의 다른 곳에 같은 문장이 있음'),
'VLN-I-061':(IND,SRC5+'. 같은 것은 인원수와 악기 이름뿐'),
'VLA-I-002':(IND,SRC5),'VLA-I-003':(IND,SRC5),'VLA-I-013':(IND,SRC5),'VLA-I-020':(IND,SRC5),
'VLA-I-026':(IND,'VLN-I-041과 같음'),
'VLA-I-033':(DEP,'VLN-I-035와 같음'),
'VLA-I-049':(IND,'VLN-I-056과 같음'),'VLA-I-059':(IND,SRC5+'. 같은 것은 인원수와 악기 이름뿐'),
'VCL-I-002':(IND,SRC5),'VCL-I-003':(IND,SRC5),'VCL-I-024':(IND,SRC5),
'VCL-I-039':(UNK,'인용한 문장은 이음줄로 적는다는 말이고, 바로 이웃한 문장이 Hugill과 6낱말, 위키백과와 11낱말 같음. 새로 더한 내용이 없음'),
'VCL-I-055':(IND,'VLN-I-056과 같음'),
'DBS-I-004':(IND,SRC5),'DBS-I-005':(IND,SRC5),'DBS-I-015':(IND,SRC5),
'DBS-I-023':(IND,'Stevens만 개방현이 있어야 한다고 말함. Hugill에 없는 내용'),
'DBS-I-042':(IND,SRC5+'. 같은 것은 인원수와 악기 이름뿐'),
'DBS-I-044':(DEP,'뜻 있는 낱말의 75%가 겹침(활이 짧다). 도구의 기준대로 하나로 셈')}
merge={DEP,RE,UNK}
rows=[]
for ins,d in D.items():
  S={s['source_id']:s for s in d['sources']};ov={}
  for r in json.load(open(f'build/p2f1/ov_{ins}.json'))['rows']: ov.setdefault(r['claim'],[]).append(r)
  rel=[r['id'] for r in json.load(open(f'docs/ike/{ins}/composition_rules.json'))['rules']] 
  rules=json.load(open(f'docs/ike/{ins}/composition_rules.json'))['rules']
  bow=json.load(open('docs/ike/common/bowed_strings.json'))
  for c in d['claims']:
    if c['id'] not in M: continue
    st,why=M[c['id']]
    kind={}
    for e in c['evidence']:
      s=S[e['source_id']]
      if e['supports']=='yes': kind[s['origin_group']]=s['kind']
    g=set(kind);ne={x for x in g if kind[x]!='tertiary'}
    g2,ne2=set(g),set(ne)
    if st in merge:
      ne2.discard('stevens');g2.discard('stevens')
      if c['id'] in('VLN-I-039','VLN-I-050'): g2.add('wikipedia')
    t=c['tier'];need_ne=2 if t=='T1' else 1
    ok=len(g2)>=2 and len(ne2)>=need_ne if t!='T3' else len(ne2)>=1
    rows.append(dict(claim=c['id'],statement=c['statement'],tier=t,verdict_before=c['verdict'],status=st,why=why,
      independent_before=dict(groups=sorted(g),non_encyclopedic=len(ne)),independent_after=dict(groups=sorted(g2),non_encyclopedic=len(ne2)),
      still_meets_tier=ok,rules=[r['id'] for r in rules if c['id'] in r['claims']],
      common=[b['id'] for b in bow['candidates'] if c['id'] in json.dumps(b)],
      evidence=[{k:r.get(k) for k in('source','run','run_text','run_page','jaccard','near','page_run')} for r in ov.get(c['id'],[])]))
json.dump(dict(schema='ike.source_audit.v1',date='2026-12-26',criteria='docs/ike/IKE_P2F1_PLAN.md 2장',pair=['stevens','philharmonia'],rows=rows),open('docs/ike/p2f1/bowed_source_audit.json','w'),ensure_ascii=False,indent=1)
from collections import Counter
print(Counter(r['status'] for r in rows),len(rows))
for r in rows:
  if r['status']!=IND: print(r['claim'],r['status'],r['independent_before'],r['independent_after'],r['still_meets_tier'],r['rules'],r['common'])
print([r['claim'] for r in rows if not r['still_meets_tier']])
