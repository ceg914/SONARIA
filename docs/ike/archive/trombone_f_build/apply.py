"""비교 검토의 지적을 옮긴다(2판). make.py 다음에 한 번 돌린다."""
import json
from pathlib import Path
B='docs/ike/trombone_f/'; D='2026-12-26'; R=json.load(open('build/trombone_f/review.json')); d=json.load(open(B+'research.json')); q=json.load(open(B+'composition_rules.json')); by={c['id']:c for c in d['claims']}
assert d['revision']==1
H=lambda c,t,a,b,r,w: c['history'].append({'date':D,'type':t,'from':a,'to':b,'reason':r,'by':w,'criteria_version':'v4','cause':'none'})
for i,v in R['claims'].items():
    c=by[i]; H(c,'reviewed',c['verdict'],c['verdict'],f"비교 검토 판정 {v['verdict']}(1번째 문장)",'비교 검토 세션'); c['review'].update(state='reviewed',wording_rev=1,verdict='cannot_verify' if v['verdict']=='hold' else v['verdict'],ref=B+'review.json#comparison')

c=by['TBF-I-005']; c['statement']=R['claims']['TBF-I-005']['proposed_statement']; c['wording_rev']=2; H(c,'restated',c['verdict'],c['verdict'],"비교 검토: '일부 음'이라는 한정이 빠졌다",'본 조사 세션')
c=by['TBF-I-006']; H(c,'status_change',c['verdict'],'held','비교 검토: 밸브 트릴을 직접 말하는 단체가 TOR 하나다. 백과의 말은 다른 자리의 이야기다','본 조사 세션'); c.update(verdict='held',approved_value=None,conditions=[],hold_reason='insufficient_sources',needed='밸브로 내는 트릴을 직접 말하는 다른 단체 하나'); c['evidence'][1].update(supports='partial',note='다른 자리를 고를 수 있어 트릴에 도움이 된다는 말이다')
by['TBF-I-003']['notes']+='. Yamaha는 자리가 악기의 사양과 설정에 따라 달라 튜너로 확인하라고 한다'
by['TBF-I-004']['notes']='Yamaha는 밸브 관을 반음 낮춰 E 밸브로 쓸 수 있는 악기도 있고, 그때는 가장 낮은 음이 달라진다고 한다'
for r in d['capability_matrix']:
    if r['instrument_claim']=='TBF-I-006': r['instrument']='unknown'
d['revision']=2; d['revision_history'].append(dict(revision=2,date=D,what='비교 검토 반영. 문장을 고친 주장 TBF-I-005, 보류로 내린 주장 TBF-I-006'))
def fix(i,why,**k):
    r=next(x for x in q['rules'] if x['id']==i); r.setdefault('history',[]).append(dict(date=D,reason='비교 검토: '+why,previous={a:r.get(a) for a in k})); r.update(k)
fix('TBF-R-01','falset 예외가 빠졌고, 음역의 근거가 이어져 있지 않았다. 자리 번호가 자료마다 다르다',rule=R['rules']['TBF-R-01']['proposed_rule'],ai_action='밸브를 쓸 때의 자리를 1번부터 차례로 센 번호로 보여 준다. TOR의 이름(I~VII, V 없음)과 다를 수 있고 악기마다 달라 주자가 확인해야 한다고 알린다. 악보에 F 밸브 악기라고 적는 안을 낸다',base_claims=['TBN-I-006','TBN-I-012'],note='아래끝 C2와 falset 예외는 기본 테너의 주장에서 왔다')
next(x for x in q['rules'] if x['id']=='TBF-R-03')['base_claims']=['TBN-I-011','TBN-I-025']
q['rules']=[x for x in q['rules'] if x['id']!='TBF-R-04']; q['unconfirmed'].append(dict(topic='밸브 트릴',enforcement='none',why='직접 말한 단체가 TOR 하나다. 어느 음에서 되는지도 모른다',claims=['TBF-I-006'],if_user_asks='TOR는 트리거 트릴이 된다고 적는다고 출처를 붙여 알린다. 어느 음에서 되는지는 확인되지 않았다고 답한다'))
json.dump(d,open(B+'research.json','w'),ensure_ascii=False,indent=1); json.dump(q,open(B+'composition_rules.json','w'),ensure_ascii=False,indent=1)
