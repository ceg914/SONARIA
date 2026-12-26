import json,sys
sys.path.insert(0,'docs/ike/tools');import ike_rule_check as K
B='docs/ike/double_bass/';F=B+'composition_rules.json';r=json.load(open(F));d=json.load(open(B+'research.json'));pc=json.load(open(B+'patch/patch_claims.json'))
C={c['id']:c for c in d['claims']};S={s['source_id']:s for s in d['sources']}
DER=['extension','five_string','solo_tuning','fifths_tuning']
r['structures']={'own':'standard','derived':DER,'note':'표준 조율, 익스텐션 없는 4현이 이 파일의 구조다'}
R={x['id']:x for x in r['rules']+r['patch_rules']['rules']}
def edit(i,why,**k):
  x=R[i];x.setdefault('history',[]).append({'date':'2026-12-26','stage':'P2-F.1','reason':why,'previous':{a:x.get(a) for a in k}});x.update(k)
if not any(h.get('stage')=='P2-F.1' for h in R['DBS-R-02'].get('history',[])):
  edit('DBS-R-02','P2-F.1 검토: 덧붙임이 보류 주장(DBS-I-018, 019)의 내용을 사실로 적었다',note='5현에 관한 주장(DBS-I-018, DBS-I-019)은 보류이므로 이 규칙은 5현을 판단하지 않는다.')
  edit('DBS-R-13','P2-F.1 검토: 인공 하모닉스를 뒤로 미루는 말이 보류 주장(DBS-I-076)에 기댔고, 어렵다는 자료는 근거 주장에 없다',
    rule='2~5번째 배음의 자연 하모닉스는 개방현보다 12, 19, 24, 28반음 높은 음이다. 인공 하모닉스는 짚은 음의 완전4도 위나 완전5도 위를 건드려 내며, 짚은 음보다 각각 24반음, 19반음 높은 음이 난다.',
    ai_action='자연 하모닉스로 낼 수 있는 음을 보여 준다.',note='인공 하모닉스를 피하라는 문장(DBS-I-076)과 다섯째 배음보다 높은 배음(DBS-I-074)은 보류다.',claims=['DBS-I-072','DBS-I-075'])
if not any('이름이 빠져' in h['reason'] for h in R['DBS-R-03'].get('history',[])):
  W='P2-F.1 자동 검사: 한 단체의 말인데 이름이 빠져 있었다'
  edit('DBS-R-03',W,note=R['DBS-R-03']['note']+' 테너·높은음자리표에서 옥타브를 밝히라는 말은 TOR의 것이다.')
  edit('DBS-R-06',W,note='나누어 맡기는 것은 Hugill, 합주에서 한 사람의 세 음·네 음 화음을 피하라는 것은 TOR의 말이다.')
  edit('DBS-R-08',W,note='다른 자리표에서 옥타브를 어떻게 읽는지 밝히라는 말은 TOR의 것이다.')
  edit('DBS-R-11',W,note='빠르기에 달렸다는 말은 Stevens가 현악기 일반에 대해 한 것이다. 활이 짧아 한 활의 시간이 더 짧다는 말은 TOR의 것이다.')
v=lambda value,claim,**k:{'value':value,'claim':claim,**k}
P=dict(pitch=True);cd=lambda c,n,m:{'claim':c,'n':n,'mark':m}
X={
'DBS-R-01':dict(exclusions=DER,pitch_domain='sounding',marks=['익스텐션이 없는','표준 조율'],values=[v(28,'DBS-I-004',path='',**P)]),
'DBS-R-02':dict(structures=['extension'],asks_for='extension',pitch_domain='sounding',marks=['익스텐션'],conditions=[cd('DBS-I-015',0,'저음 C 익스텐션이 있으면')],values=[v(24,'DBS-I-015',path='',**P),v(27,'DBS-I-004',derived='28-1')]),
'DBS-R-03':dict(structures=['any'],pitch_domain='written',conditions=[cd('DBS-I-003',0,'낮은음자리표의 관현악 파트')]),
'DBS-R-04':dict(exclusions=DER,pitch_domain='sounding',marks=['익스텐션 없는','표준 조율']),
'DBS-R-05':dict(conditions=[cd('DBS-I-023',0,'개방현이 없으면'),{'claim':'DBS-I-023','n':1,'skip':'세 음 이상을 말하지 않는 규칙이다'}]),
'DBS-R-06':{},
'DBS-R-07':dict(pitch_domain='sounding',conditions=[cd('DBS-I-005',0,'음역 표의 끝')],values=[v(67,'DBS-I-005',path='',**P)]),
'DBS-R-08':dict(pitch_domain='written'),
'DBS-R-09':dict(not_used=[{'claim':'DBS-I-030','group':'stevens','why':'제1포지션이라는 말을 규칙에 쓰지 않음'}],conditions=[cd('DBS-I-030',0,'낮은 포지션에서')],values=[v(2,'DBS-I-030',path='')]),
'DBS-R-10':{},'DBS-R-11':{},'DBS-R-12':{},
'DBS-R-13':dict(structures=['any'],pitch_domain='sounding',plain_numbers=[2,4,5],values=[v(12,'DBS-I-072',path='partials.2'),v(19,'DBS-I-072',path='partials.3'),v(24,'DBS-I-072',path='partials.4'),v(28,'DBS-I-072',path='partials.5'),v(24,'DBS-I-075',path='touch_semitones.5'),v(19,'DBS-I-075',path='touch_semitones.7')]),
'DBS-R-14':{},'DBS-R-15':dict(conditions=[cd('DBS-I-063',0,'재즈에서는')]),
'DBS-R-16':dict(exclusions=['extension'],structures=['standard','solo_tuning'],pitch_domain='sounding',marks=['그 조율의 가장 낮은 개방현']),
'DBS-R-17':{},
'DBS-R-18':dict(structures=['solo_tuning'],asks_for='solo_tuning',pitch_domain='sounding',conditions=[cd('DBS-I-020',0,'사용자가 고를 때만')]),
'DBP-R-01':dict(pitch_domain='sounding',plain_numbers=[],values=[v(n,'DBS-P-001') for n in(24,60,84,88)]),
'DBP-R-02':dict(pitch_domain='sounding',marks=['익스텐션이 없는'],values=[v(n,'DBS-P-002') for n in(24,27)]),
'DBP-R-03':dict(values=[v(26,'DBS-E-003'),v(42,'DBS-E-003'),v(57,'DBS-E-003'),v(7,'DBS-E-003',derived='7.4',tol=.5),v(15,'DBS-E-003',derived='14.7',tol=.5),v(6,'DBS-E-003',derived='5.8',tol=.5),v(8,'DBS-E-003',derived='8.0',tol=.5),v(40,'DBS-E-003')]),
'DBP-R-04':dict(values=[v(n,'DBS-E-002') for n in(54,57,50,53,35,47,30,36)]),
'DBP-R-05':dict(values=[v(52,'DBS-P-006'),v(147,'DBS-P-006')]),
'DBP-R-06':dict(values=[v(10,'DBS-E-005',derived='10.1',tol=.2)]),
'DBP-R-07':dict(values=[v(62,'DBS-P-003'),v(63,'DBS-P-003')]),
'DBP-R-08':{},'DBP-R-09':dict(values=[],plain_numbers=[85]),'DBP-R-10':dict(plain_numbers=[1])}
new={'DBS-R-05','DBS-R-16','DBS-R-18','DBP-R-03'}
for i,x in R.items():
  k=X[i];patch=x['about']=='patch'
  att=[]
  for c in x['claims']:
    if c in C:
      g={S[e['source_id']]['origin_group'] for e in C[c]['evidence'] if e['supports']=='yes' and S[e['source_id']]['kind']!='tertiary'}
      if len(g)==1: att.append({'claim':c,'group':next(iter(g))})
  x['check']={'structures':['any'] if patch else ['standard'],'exclusions':[],'conditions':[],'pitch_domain':'none','values':[],'attribution':att,**k}
  st='needs_reread' if i in('DBS-R-02','DBS-R-13','DBS-R-03','DBS-R-06','DBS-R-08','DBS-R-11') else 'reviewed'
  x['check']['review']={'state':st,'ref':'docs/ike/p2f1/rules_answer.json' if i in new or st!='reviewed' else 'docs/ike/double_bass/review.json','rule_sha':K.rule_sha(x)}
K.stamp(r,d,pc)
json.dump(r,open(F,'w'),ensure_ascii=False,indent=1);open(F,'a').write('\n')
