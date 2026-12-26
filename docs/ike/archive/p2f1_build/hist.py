# P2-F에서 실제로 틀렸던 규칙 문장을 지금의 check 칸으로 다시 검사한다. K08(문장이 바뀜)은 어떤 변화든 잡으므로 세지 않는다.
import json,sys,copy
sys.path.insert(0,'docs/ike/tools');import ike_rule_check as K
B='docs/ike/double_bass/';r=json.load(open(B+'composition_rules.json'));d=json.load(open(B+'research.json'));pc=json.load(open(B+'patch/patch_claims.json'));out=[]
for x in r['rules']+r['patch_rules']['rules']:
  for n,h in enumerate(x.get('history',[])):
    if not h.get('previous'):continue
    q=copy.deepcopy(r);y=next(z for z in q['rules']+q['patch_rules']['rules'] if z['id']==x['id'])
    # 그때의 모습: 이 판과 그 뒤에 바뀐 칸을 되돌린다
    for g in reversed(x['history'][n:]): y.update({k:v for k,v in (g.get('previous') or {}).items()})
    y['check']['review']={'state':'not_reviewed'}
    e=sorted({a['code'] for a in K.check_rules(q,d,pc)['errors'] if a['rule']==x['id'] and a['code']!='K08'})
    out.append(dict(rule=x['id'],stage=h.get('stage','P2-F'),reason=h['reason'][:90],changed=list(h['previous']),codes=e))
json.dump(out,open('docs/ike/p2f1/rule_check_history.json','w'),ensure_ascii=False,indent=1)
print(sum(bool(o['codes']) for o in out),len(out))
for o in out: print(o['rule'],o['stage'],o['changed'],o['codes'],o['reason'][:70])
