"""비교 검토를 반영한다(research 2판, 규칙 2판, 음원 주장). 바뀐 것과 그 근거만 담은 재검토 묶음을 만든다. 1판에서 한 번만 돌린다."""
import json,sys,shutil
from pathlib import Path
sys.path[:0]=['docs/ike/tools','docs/ike/archive/p2f_build']; import lib,ike_packet
D,ME='2026-12-26','본 조사 세션'; B=Path('docs/ike/double_bass'); J=lambda f:json.loads((B/f).read_text()); W=lambda f,o:(B/f).write_text(json.dumps(o,ensure_ascii=False,indent=1)+'\n')
raw=json.load(open('build/ike_sessions/p2f_cmp/answer.json')); a=raw['claims']; d,rl,pc=J('research.json'),J('composition_rules.json'),J('patch/patch_claims.json'); assert d['revision']==1
r=lib.R('double_bass'); T=r.ev; by={c['id']:c for c in d['claims']}; touched=[]
for i,v in a.items():
    c=by[i]; c['history'].append(dict(date=D,type='reviewed',**{'from':c['verdict'],'to':c['verdict']},reason=f"비교 검토 판정 {v['verdict']}(1번째 문장)",by='비교 검토 세션',criteria_version='v4',cause='none')); c['review'].update(state='reviewed',wording_rev=1,verdict=v['verdict'] if v['verdict']!='hold' else 'cannot_verify',ref='docs/ike/double_bass/review.json#comparison')
def restate(n,reason=None,value=None,st=None,add=(),drop=(),cond=None):
    i=f'DBS-I-{n:03}'; c=by[i]; old={k:c[k] for k in('statement','scope','approved_value','conditions')}
    c['statement']=st or a[i].get('proposed_statement') or c['statement']; c['wording_rev']+=1
    if value is not None: c['approved_value']=value
    if cond is not None: c['conditions']=cond
    c['evidence']=[e for k,e in enumerate(c['evidence']) if k not in drop]+list(add); c['review'].update(state='unreviewed'); touched.append(i)
    c['history'].append({'date':D,'type':'restated','from':c['verdict'],'to':c['verdict'],'reason':'비교 검토: '+(reason or a[i]['problem']),'by':ME,'criteria_version':'v4','cause':'none','previous':old,'previous_statement':old['statement']})
restate(8,drop=[k for k,e in enumerate(by['DBS-I-008']['evidence']) if 'C1-A4' in e['excerpt']])
restate(10,value='관현악에서 가장 큰 현악기')
restate(18); restate(21); restate(28,add=[T('tor_string-basics','If string multiple stops should not be divided, write non div','partial')]); restate(33); restate(35,value='Stevens: 빠르면 흐려짐. TOR: 가장 덜 민첩함')
restate(46); restate(50,add=[T('tor_right-hand-techniques','slurred staccatos are performed in the same bow')]); restate(78)
restate(26,'배포되는 값이 조건 없는 한계처럼 읽힌다(release 의견)',value='개방현을 하나 넣기를 권함(없어도 되지만 까다롭다는 자료가 있음)')
restate(73,'배포되는 값에 견주는 대상이 없었다(release 의견)',value='바이올린·비올라보다 잘 남'); restate(76,'배포되는 값에 범위가 없었다(release 의견)',value='관현악에서는 피함')
assert not r.BAD,r.BAD
P={c['id']:c for c in pc['claims']}
def patch(i,st,why): P[i]['history']=[dict(date=D,reason='비교 검토: '+why,previous=P[i]['statement'])]; P[i]['statement']=st
patch('DBS-P-006',raw['patch']['DBS-P-006']['proposed_statement'],raw['patch']['DBS-P-006']['problem'])
patch('DBS-E-003',raw['patch']['DBS-E-003']['proposed_statement'].replace('뒤 소리가 끝난다','뒤 녹음이 가장 큰 때보다 40 dB 작아진다'),'측정 파일에는 마지막 소리(8.0~15.2초, 6.3~8.6초)와 40 dB 작아지는 때가 따로 있다. 앞의 값을 쓰면서 무엇을 쟀는지 적지 않았다. 다른 악기와 같은 40 dB 기준으로 맞춘다')
A={x['id']:x for x in rl['rules']+rl['patch_rules']['rules']}; RT=[]
def rule(i,new=None,why=None,**k):
    x=A[i]; v=raw['rules'][i]; x['history']=[dict(date=D,reason='비교 검토: '+(why or v['problem']),previous={'rule':x['rule'],**{q:x.get(q) for q in k}})]; x.update(rule=new or v.get('proposed_rule') or x['rule'],**k); RT.append(i)
rule('DBS-R-01'); rule('DBS-R-02',note='5현의 다섯째 줄이 어느 음인지는 보류다(DBS-I-019)')
rule('DBS-R-04',note='배치가 있다는 것은 줄이 모자라지 않다는 뜻뿐이다. 손이 닿는지, 활로 함께 그을 수 있는지는 말하지 않는다. 다른 조율이면 그 개방현으로 바꾸어 계산한다')
rule('DBS-R-05'); rule('DBS-R-06',why='참고 의견: 나누지 않는 표기가 빠졌다',ai_action='파트를 나누는 안을 낸다. 사용자가 non div.를 적었으면 그대로 둔다')
rule('DBS-R-10'); rule('DBS-R-13',ai_action='자연 하모닉스로 낼 수 있는 음을 보여 준다. 인공 하모닉스를 먼저 제안하지 않는다'); rule('DBS-R-14',raw['rules']['DBS-R-14']['proposed_rule'].split(' (note')[0],note='Hugill은 5초쯤, TOR은 어림으로 달 때 적어도 4초와 뗄 때 2초를 적는다')
rule('DBS-R-16',note='계산기는 가장 낮은 개방현의 음 자체도 표시한다. 손가락으로 누르지 않는 음이라고 본 계산의 가정이고 근거 주장이 아니다')
rule('DBS-R-18',why='참고 의견: 연주 도중에 바꾸지 않는다는 말은 근거 주장에 없다. 높은 줄을 더한 5현도 있다',note='독주 조율에는 보통 가는 줄을 쓴다(DBS-I-021). 드물게 높은 줄을 더한 5현도 있다',ai_action='관현악 파트에는 표준 조율을 쓴다. 5현이면 더한 줄이 위인지 아래인지와 그 음을 사용자에게 묻는다')
rule('DBP-R-03'); rule('DBP-R-04',A['DBP-R-04']['rule'].replace('54~57번은 반음쯤 낮게 나온다고 표시한다.','54~57번은 반음쯤, 50~53번은 35~47센트 낮게 나온다고 표시한다.').replace('피치카토 36번 근처','피치카토 35·36번'),'참고 의견: 35센트 넘게 낮은 자리가 더 있다')
rule('DBP-R-05'); rule('DBP-R-10')
P['DBS-E-002']['history']=[dict(date=D,reason='규칙이 쓰는 50~53번과 35번의 값을 더했다',previous=P['DBS-E-002']['statement'])]; P['DBS-E-002']['statement']=P['DBS-E-002']['statement'].replace('96~99센트 낮다. 피치카토 36번은 39.5센트','96~99센트, 50~53번은 35~47센트 낮다. 피치카토 35번은 40.9센트, 36번은 39.5센트')
rl['rev']=2; rl['defaults']['reading']='배포 데이터의 physical_limits 칸은 이름이 그럴 뿐 관습과 권고도 들어 있다. 물리적으로 안 된다고 읽지 않는다. techniques와 notation의 미확인 표시는 음원과의 연결이 없다는 뜻이고 악기 주장이 미확인이라는 뜻이 아니다'
d['revision']=2; d['revision_history'].append(dict(revision=2,date=D,what='비교 검토 반영: '+', '.join(touched)))
W('research.json',d); W('composition_rules.json',rl); W('patch/patch_claims.json',pc)
RP={i:A[i] for i in RT}; base={c for x in RP.values() for c in x['claims'] if c in by}; held=sorted(c for c in base if by[c]['verdict']=='held'); only=set(touched)|(base-set(held)); OUT=Path('build/ike_sessions/p2f_re_in'); shutil.rmtree(OUT,ignore_errors=True); OUT.mkdir()
def brief(c,full):
    ev=c['evidence'] if full else c['evidence'][:3]
    return f"## {c['id']}{' (고침)' if full else ' (규칙의 근거. 고치지 않음)'} [{c['tier']}·{c['nature']}·{c['verdict']}] 범위: {c['scope']}\n{c['statement']}\n값 {json.dumps(c['approved_value'],ensure_ascii=False)} | 조건 {c['conditions']}\n"+'\n'.join(f"- {e['source_id'][4:]} {e['supports']}{' 악기군' if e.get('family_scope') else ''}: ⟦{e['excerpt']}⟧" for e in ev)
x='\n\n'.join(brief(by[i],i in touched) for i in sorted(only))
x+='\n\n# 보류인데 규칙이 가리키는 주장\n'+'\n'.join(f"{i}: {by[i]['statement']} — {by[i]['needed']}" for i in held)
x+='\n\n# 음원 주장(고침)\n'+'\n'.join(f"{i}: {P[i]['statement']} | 한계: {P[i]['limits']}" for i in('DBS-P-006','DBS-E-002','DBS-E-003'))+'\nDBS-E-006(고치지 않음): '+P['DBS-E-006']['statement']
x+='\n\n# 규칙(고침)\n'+'\n'.join(json.dumps({k:v[k] for k in('id','rule','enforcement','claims','ai_action','nature','note','setting') if k in v},ensure_ascii=False) for v in RP.values())+'\n\n# 규칙 전체에 걸리는 말\n'+json.dumps(rl['defaults'],ensure_ascii=False)
m=J('patch/vsco_ks.json'); q=m['render_checks']['PE-07']['by_keyswitch']; pj=J('patch/pitch_judge.json')['patches']['BassesPizzicato']['rows']
x+='\n\n# 측정값\n40 dB 작아지는 때(초, 건반 26/42/57): '+str({k:[v['max_sustain_s'] for v in q[k]['keys'].values()] for k in('84','85','86')})+'\nVSCO 센트: '+str({n:{k:v for k,v in m['per_key'][s]['cents'].items() if k in ks} for n,s,ks in(('트레몰로','86',[str(z) for z in range(50,58)]),('피치카토','88',['34','35','36','37']),('스피카토','87',['30']))})+'\nSonatina 합주 피치카토 rr1/rr2 센트: '+str([[z['pe02_cents'] for z in pj if t in z['sample']] for t in('rr1','rr2')])
(OUT/'packet.md').write_text(x); print('고친 주장',len(touched),'근거로 실은 주장',len(only)-len(touched),'규칙',len(RP),'글자',len(x))
s=open('docs/ike/prompts/reread_low_brass.txt').read()
for u,v in(('비교 검토 뒤에 고친 트롬본 주장(TBN-I)과 튜바 주장(TUB-I), 음원 주장(TBN-P/E, TUB-P/E), 규칙(TBN-R, TUB-R, TBP-R, TUP-R)','비교 검토 뒤에 고친 더블베이스 주장(DBS-I), 음원 주장(DBS-P/E), 규칙(DBS-R, DBP-R)'),('트롬본과 튜바는 적은 음이 그대로 난다. Stevens의 음 이름은 C3이 가운데 도다. MIDI 60은 C4다. 기본 대상은 F 밸브 없는 테너 트롬본과, 조가 미확인인 관현악 튜바다.','더블베이스는 적은 음보다 한 옥타브 낮게 난다. MIDI 60은 C4다. 기본 대상은 표준 조율의 관현악 4현이고 익스텐션이 없다.'),('트롬본의 말, 튜바의 말, 금관 전체의 말, 음원의 말이','더블베이스의 말, 다른 현악기의 말, 활현악기 전체의 말, 다른 형태(익스텐션, 5현, 독주 조율)의 말, 음원의 말이'),('packet.md의 모든 주장 ID(음원 주장 포함)와 규칙 ID를 넣는다.','(고침)이라고 적힌 주장과 음원 주장, 규칙의 ID를 모두 넣는다. 고치지 않은 것은 문제가 있을 때만 넣는다.')): assert s.count(u)==1,u; s=s.replace(u,v)
open('docs/ike/prompts/reread_double_bass.txt','w').write(s)
