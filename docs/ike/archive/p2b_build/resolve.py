import json,sys,subprocess
from lib import *
D='2026-12-24'; CMP=json.load(open('build/ike_p2b/cmp.json')); CMP=CMP.get('answer',CMP); CH={}
for i,p in(('viola','VLA'),('cello','VCL')):
    subprocess.run([sys.executable,f'build/ike_p2b/{i}.py'],check=True,stdout=subprocess.DEVNULL)
    r=R(i); ev=r.ev; f=f'docs/ike/{i}/research.json'; d=json.load(open(f)); by={c['id']:c for c in d['claims']}; ch=CH[i]=[]; REF=f'docs/ike/{i}/review.json#comparison'
    def h(x,t,fr,to,why,who='본 조사 세션(조정)',cause='none',**k): x['history'].append({'date':D,'type':t,'from':fr,'to':to,'reason':why,'by':who,'criteria_version':'v4','cause':cause,**k})
    for k,x in by.items():
        v=CMP['claims'].get(k,{}).get('verdict')
        if v is None: continue
        h(x,'reviewed',x['verdict'],x['verdict'],f'비교 검토 판정 {v}(1판 문장)','비교 검토 세션')
        if v=='agree': x['review'].update(state='reviewed',wording_rev=1,verdict='agree',ref=REF)
    def edit(n,why,st=None,verdict=None,add=(),drop=(),cause='error_found',quiet=False,**kw):
        x=by[f'{p}-I-{n:03}']; old=x['verdict']
        if add or drop:
            x['evidence']=[e for k,e in enumerate(x['evidence']) if k not in drop]+list(add); h(x,'evidence_added',old,old,why,cause='new_evidence')
        if quiet: x.update(kw); return
        if st or verdict or kw:
            prev=x['statement']; x['wording_rev']+=1; ch.append(x['id']); x['statement']=st or prev; x.update(kw)
            h(x,'restated',old,old,why,cause=cause,previous_statement=prev)
            if verdict and verdict!=old: x['verdict']=verdict; h(x,'status_change',old,verdict,why,cause=cause)
            for k in('verdict','ref'): x['review'].pop(k,None)
            x['review'].update(state='unreviewed',wording_rev=0)
            if x['verdict']!='held': x.pop('hold_reason',None); x.pop('needed',None)
    pp=lambda n,**a: by[f'{p}-I-{n:03}'].get('conflicts',[])+[dict(a)]
    DIV=lambda: ev('vn_tor_left-hand-techniques','Most orchestras will convert multiple stops into divisi')
    TUN=['표준 조율일 때의 값이다. 줄을 낮춰 매는 스코르다투라에는 쓰지 않는다']
    edit(2,'비교 검토: 배포 데이터에 표준 조율 조건이 빠짐',quiet=True,conditions=TUN)
    if i=='viola':
        edit(15,'비교 검토: 독주에서 활로 켤 때의 말인데 범위가 넓음','한 연주자가 활로 켜는 세 음 화음은 세게 켤 때만 잠깐 함께 울리고, 그 밖에는 보통 펼쳐서 낸다.',scope='현대 표준 어쿠스틱 비올라. 한 연주자가 활로 켤 때(합주에서는 보통 나눈다)')
        edit(20,'비교 검토: 두 단체가 함께 받치는 것은 C현뿐이다. G현은 자료가 다르다','C현은 개성이 뚜렷하고 어둡다. Philharmonia는 낮은 줄들이 풍부하고 어두워 줄을 지정해 쓰는 일이 흔하다고 하지만, Stevens는 G현을 특징이 적은 줄로 적는다.')
        edit(26,'비교 검토가 찾은 둘째 단체의 근거로 보류를 풂',verdict='approved',approved_value='가능',add=[ev('vn_st_02b','Staccato notes are sounded in a detached and distinctly separate')],cause='new_evidence')
        edit(33,'비교 검토가 찾은 둘째 단체의 근거로 보류를 풂. 첼로와 같은 기준으로 맞춤',verdict='approved',approved_value='가능',add=[ev('vn_st_02b','bow, without breaks... successive notes in performance, connected')],cause='new_evidence')
        c51=next(c for c in json.load(open('docs/ike/cello/research.json'))['claims'] if c['id']=='VCL-I-051')
        edit(18,'비교 검토: 값만 나가면 바이올린의 손 폭을 써도 된다고 읽힘',quiet=True,approved_value='바이올린과 거의 같되 간격을 더 벌림')
    else:
        edit(5,'비교 검토: 옛 악보의 예외가 배포 데이터에서 빠짐',quiet=True,conditions=['옛 악보에는 높은음자리표를 한 옥타브 높게 적은 것이 있다'])
        edit(7,'비교 검토: 값과 문장이 다름. 재검토: 바이올린족이라는 말을 직접 받치는 비백과 인용문이 없어 뺌','첼로는 바이올린과 비올라보다 상당히 크고 비올라보다 한 옥타브 낮게 조율하며, 현악 파트에서 테너와 베이스 성부를 맡는 악기다.',approved_value='현악 파트의 테너·베이스',add=[ev('vc_phil','The cello is the tenor voice in the string section.'),ev('vc_tor','often takes on the baritone or bass role of the string section')])
        edit(16,'비교 검토: 언제나 펼친다는 뜻으로 읽히고 독주 조건이 빠짐','한 연주자가 활로 켜는 세 음과 네 음 화음은 보통 펼쳐서 낸다.',scope='현대 표준 어쿠스틱 첼로. 한 연주자가 활로 켤 때(합주에서는 보통 나눈다)')
        edit(24,'비교 검토: 두 단체가 함께 받치는 것은 C현뿐이다. G현은 자료가 다르다','C현은 깊고 풍부하다. Philharmonia는 낮은 줄들이 풍부하고 어두워 줄을 지정해 쓰는 일이 흔하다고 하지만, Stevens는 G현을 특징이 적은 줄로 적는다.')
        edit(36,'비교 검토: 완전4도를 건드리는 방법 하나로 정의함','인공 하모닉스는 한 음을 짚고 같은 줄의 위쪽을 가볍게 건드려 내는 연주법이다. 흔히 완전4도 위를 건드려 두 옥타브 높은 음을 내며, 첼로에서 이 방법은 엄지 포지션으로 한다.')
    edit(57 if i=='viola' else 63,'비교 검토 메모: My Music Theory는 divisi의 낱말 뜻만 말해 TOR 근거를 더함',add=[DIV()])
    if i=='viola':
        for m in d['capability_matrix']:
            if m['technique'] in('legato','staccato'): m['instrument']='yes'
    if r.BAD: print('BAD',r.BAD)
    d['revision']=2; d['revision_history'].append({**d['revision_history'][0],'revision':2} if False else d['revision_history'][0]) if False else None
    if '--re' in sys.argv:
        RE=json.load(open('build/ike_p2b/re.json')); RE=RE.get('answer',RE); R2=json.load(open('build/ike_p2b/re2.json')); RE['claims']['VCL-I-007']=R2.get('answer',R2)['claims']['VCL-I-007']
        for k in ch:
            v=RE['claims'][k]['verdict']; x=by[k]; h(x,'reviewed',x['verdict'],x['verdict'],f'재검토 판정 {v}({x["wording_rev"]}판 문장)','재검토 세션')
            if v=='agree': x['review'].update(state='reviewed',wording_rev=x['wording_rev'],verdict='agree',ref=f'docs/ike/{i}/review.json#reread')
    json.dump(d,open(f,'w'),ensure_ascii=False,indent=1)
json.dump(CH,open('build/ike_p2b/changed.json','w')); print({k:len(v) for k,v in CH.items()})
