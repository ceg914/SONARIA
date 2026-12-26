import json,re,sys
sys.path.insert(0,'docs/ike/tools');import ike_rule_check as K
from pathlib import Path
P=Path('docs/ike/double_bass/composition_rules.json');raw=P.read_text();R=json.loads(raw);ref='docs/ike/p2f2/review_answer.json'
A=json.load(open(ref));old={r['id']:r for r in json.load(open('docs/ike/archive/p2f2_before/double_bass_composition_rules.json'))['rules']};log=[]
for a in A['rules']:
  r=next(r for r in R['rules'] if r['id']==a['id']);ok=a['verdict']=='동의'
  if ok: r['check']['review']=dict(state='reviewed',ref=ref,rule_sha=K.rule_sha(r))
  f=('rule','ai_action','note');log.append(dict(id=a['id'],before={k:old[a['id']].get(k) for k in f},after={k:r.get(k) for k in f},state_before='needs_reread',state_after=r['check']['review']['state'],basis=a['basis'],review=a['verdict'],next='없음(제품 통합은 STEP 3)' if ok else '고친 ai_action의 재검토'))
sug={c['id']:c['suggested'] for c in json.load(open('docs/ike/p2f1/rules_answer.json'))['claims']}
for a,i in zip(A['claims'],('violin','viola','cello')):
  c=next(c for c in json.load(open(f'docs/ike/{i}/research.json'))['claims'] if c['id']==a['id'])
  log.append(dict(id=a['id'],before=c['statement'],after=c['statement'],reviewed_wording=sug[a['id']],state_before='held',state_after=c['verdict'],basis=a['problem'],review=a['verdict'],next='Hugill 표제를 넣은 묶음(p2f2/reread_packet.md)으로 좁힌 문장 재검토'))
R['adopted_without_reread']=['DBS-R-03'];R['reread_p2f2']=dict(agreed=[l['id'] for l in log if l['review']=='동의'],restated_not_reread=['DBS-R-03'],ref=ref)
P.write_text(json.dumps(R,ensure_ascii=False,indent=len(re.match(r'\{\n( *)',raw).group(1)))+('\n' if raw.endswith('\n') else ''))
Path('docs/ike/p2f2/change_record.json').write_text(json.dumps(log,ensure_ascii=False,indent=1)+'\n')
