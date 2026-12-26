import json,re,subprocess,sys
sys.path.insert(0,'docs/ike/tools');import ike_rule_check as K
from pathlib import Path
D=Path('docs/ike');ref='docs/ike/p2f2/reread_answer.json';A=json.load(open(ref));assert all(x['verdict']=='동의' for x in A['rules']+A['claims'])
def save(p,o,raw): p.write_text(json.dumps(o,ensure_ascii=False,indent=len(re.match(r'[\[{]\n( *)',raw).group(1)))+('\n' if raw.endswith('\n') else ''))
def edit(p,f): raw=Path(p).read_text();o=json.loads(raw);f(o);save(Path(p),o,raw)
log=json.load(open(D/'p2f2/change_record.json'));L={x['id']:x for x in log}
def rules(R):
  r=next(r for r in R['rules'] if r['id']=='DBS-R-03');r['check']['review']=dict(state='reviewed',ref=ref,rule_sha=K.rule_sha(r))
  R['adopted_without_reread']=[];R['reread_p2f2'].update(restated_not_reread=[],reread_agreed=['DBS-R-03'],reread_ref=ref)
edit(D/'double_bass/composition_rules.json',rules)
sug={c['id']:c['suggested'] for c in json.load(open(D/'p2f1/rules_answer.json'))['claims']}
T=('SRC-TOR-ALTERNATIVE-TIMBRES','vn_tor_alternative-timbres','Fingered tremolos quickly oscillate between two pitches, resembling trills. While trills are always a half- or whole-step apart, fingered tremolos may alternate between larger intervals.')
G=('SRC-TOR-RIGHT-HAND-TECHNIQUES','vn_tor_right-hand-techniques','Slurred passages without any additional articulations are played as smoothly as possible.')
for ins,i,(src,stem,ex),ko in(('violin','VLN-I-051',T,'바이올린'),('viola','VLA-I-033',G,'비올라'),('cello','VCL-I-039',G,'첼로')):
  was=next(c for c in json.loads(subprocess.check_output(['git','show',f'46c6cab^:docs/ike/{ins}/research.json']))['claims'] if c['id']==i)
  pos=re.sub(r'\s+',' ',Path(f'build/ike_cache/txt/{stem}.txt').read_text(errors='replace')).find(ex);assert pos>=0
  def f(d):
    c=next(c for c in d['claims'] if c['id']==i);old=c['statement'];n=c['wording_rev']+1;print(i,'값',was['approved_value'],was['conditions'])
    c['evidence'].append(dict(source_id=src,locator=f'본문 {pos}번째 글자부터',read='full',supports='yes',excerpt=ex,excerpt_type='sentence',found_by='research',family_scope=dict(family='활현악기',includes='The bowed string family of the modern symphony orchestra consists of only four instruments: violin, viola, cello, and bass.',exceptions=f'찾은 말: except, unlike, cannot, impossible, only on, however, viola, cello, violin / 범위: 이 문서 전체 / 결과: 이 주법에서 {ko}를 뺀 문장은 없음')))
    v=was['approved_value'];v=sug[i] if v==old else v
    c.update(statement=sug[i],wording_rev=n,verdict='approved',approved_value=v,review=dict(state='reviewed',wording_rev=n,verdict='agree',ref='docs/ike/p2f2/reread_answer.json'))
    c.pop('hold_reason',None);c.pop('needed',None);h=dict(date='2026-12-26',by='본 조사 세션(P2-F.2)',criteria_version='v4',cause='new_evidence')
    c['history']+=[dict(h,type='evidence_added',**{'from':'held','to':'held'},reason='TOR의 문장을 더함'),dict(h,type='restated',**{'from':'held','to':'held'},reason='P2-F.1 독립 검토가 준 좁은 문장으로 바꿈',previous_statement=old),dict(h,type='status_change',**{'from':'held','to':'approved'},reason='Hugill과 TOR 두 단체가 좁힌 문장 전체를 직접 말함'),dict(h,type='reviewed',**{'from':'approved','to':'approved'},reason=f'재검토 판정 agree({n}판 문장)',by='재검토 세션(P2-F.2)',cause='none')]
    L[i].update(after=c['statement'],state_after='approved',reread='동의',reread_basis='Hugill과 TOR 두 단체',next='없음(제품 통합은 STEP 3)')
  edit(D/f'{ins}/research.json',f)
  def t(o):
    def w(x):
      if isinstance(x,dict):
        if x.get('claim')==i:
          k='real_violin' if ins=='violin' else 'real_instrument';assert x[k]=='미확인';x[k]='됨'
        [w(y) for y in x.values()]
      elif isinstance(x,list): [w(y) for y in x]
    w(o)
  edit(D/f'{ins}/technique_availability.json',t)
  subprocess.check_call([sys.executable,'docs/ike/tools/ike_release.py',f'docs/ike/{ins}/research.json',f'docs/ike/{ins}/{ins}_approved.json'],stdout=subprocess.DEVNULL)
L['DBS-R-03'].update(state_after='reviewed',reread='동의',next='없음(제품 통합은 STEP 3)')
def bow(b):
  B={c['id']:c for c in b['candidates']};x=B['BOW-07']
  x['confirmed_on'].update(viola='VLA-I-026, VLA-I-033, VLA-I-034, VLA-I-035, VLA-I-036',cello='VCL-I-031, VCL-I-039, VCL-I-040, VCL-I-041, VCL-I-042')
  x['status'].update(viola='확인',cello='확인');x['held_on'].update(viola=[],cello=[]);x['common']=True
  x['history_p2f2']='2026-12-26: 비올라와 첼로의 레가토가 좁힌 문장으로 승인돼 네 악기 모두 확인, 공통으로 되돌렸다. 좁힌 문장은 한 활에 켠다는 말을 하지 않는다. 더블베이스(DBS-I-048)도 같은 수준의 문장이다'
  y=B['BOW-09'];y['confirmed_on']['violin']='VLN-I-045, VLN-I-047, VLN-I-050, VLN-I-051, VLN-I-058, VLN-I-059';y['status']['violin']='확인';y['held_on'].pop('violin');y['history_p2f2']='2026-12-26: 바이올린의 손가락 트레몰로가 좁힌 문장으로 승인돼 확인으로 되돌렸다. 비올라와 첼로가 조건부라 공통은 아니다'
  b['confirmed_common']=['BOW-07']+b['confirmed_common']
edit(D/'common/bowed_strings.json',bow)
(D/'p2f2/change_record.json').write_text(json.dumps(log,ensure_ascii=False,indent=1)+'\n')
