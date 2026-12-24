import json,sys,subprocess
sys.path.insert(0,'build/ike_p2c'); from lib import *
CMP=json.load(open('build/ike_p2c/compare.json')); CMP=CMP.get('answer',CMP); CH={}
RE={}
for n in('reread','reread2'):
    f=Path(f'build/ike_p2c/{n}.json')
    if f.exists(): a=json.load(open(f)); RE[n]=a.get('answer',a)
subprocess.run([sys.executable,'build/ike_p2c/claims.py'],check=True,stdout=subprocess.DEVNULL)
for i in('piano','grand_piano','upright_piano'):
    p=CODE[i]; r=R(i); ev=r.ev; f=f'docs/ike/{i}/research.json'; d=json.load(open(f)); by={c['id']:c for c in d['claims']}; ch=CH[i]=[]; REF=f'docs/ike/{i}/review.json#comparison'
    def h(x,t,fr,to,why,who='본 조사 세션(조정)',cause='none',**k): x['history'].append({'date':D,'type':t,'from':fr,'to':to,'reason':why,'by':who,'criteria_version':'v4','cause':cause,**k})
    for k,x in by.items():
        v=CMP['claims'].get(k,{}).get('verdict')
        if v is None: continue
        h(x,'reviewed',x['verdict'],x['verdict'],f'비교 검토 판정 {v}(1판 문장)','비교 검토 세션')
        if v=='agree': x['review'].update(state='reviewed',wording_rev=1,verdict='agree',ref=REF)
    def edit(n,why,st=None,add=(),conf=(),cause='error_found',quiet=False,**kw):
        x=by[f'{p}-I-{n:03}']; old=x['verdict']
        if add: x['evidence']+=list(add); h(x,'evidence_added',old,old,why,cause='new_evidence')
        x['conflicts']+=[dict(value=a,source=b,reason=c,resolved=z) for a,b,c,z in conf]
        if quiet: x.update(kw); return
        prev=x['statement']; x['wording_rev']+=1; ch.append(x['id']); x['statement']=st or prev; x.update(kw)
        h(x,'restated',old,old,why,cause=cause,previous_statement=prev)
        for k in('verdict','ref'): x['review'].pop(k,None)
        x['review'].update(state='unreviewed',wording_rev=0)
    TIM=lambda s='yes': ev('fpp_II24','Its main effect is to change the timbre of the sound. If you play a loud sound with the soft pedal depressed, it will be almost as loud as without the soft pedal.',s)
    CF=('음색 변화가 주된 효과이고 센 소리는 거의 그대로 크다','SRC-FPP-II24','Fundamentals of Piano Practice의 그랜드 설명. 그래서 문장에서 얼마나 여려지는지를 말하지 않는다',True)
    if i=='piano':
        edit(3,'비교 검토: 흰 건반 52개와 검은 건반 36개는 백과만 말한다','현대 피아노의 건반은 보통 88개다.',approved_value={'keys':88})
        edit(10,'비교 검토: 댐퍼가 없는 맨 위 음의 예외가 빠졌다','댐퍼가 있는 음은 건반을 누르면 댐퍼가 줄에서 들리고, 건반을 놓으면 내려와 소리를 멈춘다. 맨 위쪽 음에는 댐퍼가 없을 수 있다.',add=[ev('tor_piano','The strings of the top octave and a half or so do not have dampers')],scope=SUB[i]+'. 어느 음까지 댐퍼가 있는지는 악기마다 다르다',approved_value='댐퍼가 있는 음은 건반을 놓으면 멈춤',conditions=['맨 위쪽 음에는 댐퍼가 없을 수 있다. 시작하는 음은 확인하지 못했다(PNO-I-011 보류)'])
        edit(14,'비교 검토: 전형적인 경우의 말을 모든 음의 말로 넓혔다','친 음은 곧바로 줄어들기 시작한다. 보통 처음에는 빠르게, 나중에는 느리게 줄어드는 두 단계를 보인다.',conditions=['보통의 경우다. 두 단계가 흐릿한 음도 있다'])
        edit(20,'비교 검토의 주석: 손가락으로 이을 수 없는 음이라는 말은 백과만 직접 말한다','댐퍼 페달로 음을 이어 레가토 효과를 낼 수 있다.')
        edit(21,'비교 검토: 그랜드에서는 음색 변화가 주된 효과라는 자료와의 상충이 빠졌다','왼쪽(소프트) 페달은 보통 소리를 여리게 하는 데 쓴다. 작동 방식은 그랜드와 업라이트가 다르고, 그랜드에서는 음색도 바뀐다.',add=[TIM('partial')],conf=[CF])
        edit(22,'비교 검토: 사람마다 다르다는 조건이 배포 데이터에서 빠진다',quiet=True,conditions=['사람마다 다르다. 악기의 한계가 아니며 더 넓게 닿는 손도 있다'])
        edit(26,'비교 검토: 낮은 배음도 드물게 있고, 옥타브를 넓히는 까닭이 둘이다','줄이 뻣뻣해 배음이 대개 정수배보다 조금 높다. 이것과 높은 음을 조금 낮게 듣는 귀의 성향을 메우려고, 높은 쪽은 조금 높게, 낮은 쪽은 조금 낮게 옥타브를 넓혀 조율한다.',add=[ev('pb_piano-tuning-an-introduction','the human ear tends to hear the higher pitches as a little flatter than they actually are')])
        edit(27,'비교 검토: 치는 방법을 트릴의 정의에 넣었다','트릴은 두 음을 빠르게 번갈아 치는 연주법이다. 손가락 움직임과 팔뚝의 돌림을 함께 쓰는 것이 도움이 된다.')
        edit(28,'비교 검토: 페달로 잇는 레가토(PNO-I-020)와 부딪친다','레가토는 음을 끊기지 않게 부드럽게 잇는 연주법이다. 손가락으로 이을 때는 다음 음을 칠 때까지 앞 음을 놓지 않는다.')
        edit(32,'비교 검토: 경향을 단정으로, 한 화음의 말을 모두의 말로 넓혔다','낮은 음역은 두껍고 무겁게 들리는 경향이 있다. 낮은 음을 촘촘히 겹친 화음은 어둡고 무겁게 들릴 수 있다.')
        edit(13,'비교 검토의 주석: 더 직접적인 근거',quiet=True,add=[ev('yam_mechanism4','Strings for bass notes are wound with copper wire')])
    elif i=='grand_piano':
        edit(1,'비교 검토: 울림판이 수평이라는 말은 백과뿐이다','줄이 수평으로 놓이고 해머가 아래에서 위로 줄을 친다.')
        edit(7,'비교 검토: 음색 변화가 주된 효과라는 자료와의 상충이 빠졌다','왼쪽 페달(우나 코르다)은 건반과 액션 전체를 옆으로 옮긴다. 세 줄인 음은 보통 두 줄만 쳐서 음색이 바뀌고 소리도 대개 여려진다. 얼마나 여려지는지는 자료마다 다르다.',add=[TIM()],conf=[CF])
    else:
        edit(1,'비교 검토: 울림판의 방향과 해머가 옆에서 친다는 말은 백과뿐이다','줄이 수직으로 선다.',approved_value={'strings':'수직'})
        edit(9,'비교 검토: 새 악기 대부분이라는 근거를 업라이트 전체로 넓혔다','새 업라이트의 가운데 페달은 대부분 소리를 크게 줄이는 머플러(연습) 페달이다. 보통 해머와 줄 사이에 얇은 펠트를 넣는다.',scope='가운데 페달이 머플러인 현대 업라이트',conditions=['머플러가 달린 악기일 때. 가운데 페달이 없거나, 저음만 이어 주거나, 왼쪽 페달과 같은 일을 하거나, 아무 기능이 없는 악기도 있다'])
        edit(14,'비교 검토의 주석: 값이 문장의 조건을 잃었다',quiet=True,approved_value='크고 좋은 업라이트는 작고 값싼 그랜드에 맞먹거나 나을 수 있음')
    assert not r.BAD,r.BAD
    first=RE.get('reread',{'claims':{}})
    for k,v in first['claims'].items():
        if k in by: h(by[k],'reviewed',by[k]['verdict'],by[k]['verdict'],f"고친 문장의 재검토 판정 {v['verdict']}",'재검토 세션')
    if first['claims'] and i=='grand_piano': edit(1,'재검토: 해머가 아래에서 친다는 말도 백과뿐이다. 재검토가 낸 좁힌 문장을 쓴다','줄이 수평으로 놓인다.',approved_value={'strings':'수평'})
    if first['claims'] and i=='upright_piano': edit(9,'재검토의 주석: 범위가 첫 문장과 어긋난다',scope=SUB[i])
    have={s['source_id'] for s in d['sources']}
    d['sources']+=[dict(source_id=r.sid(x),title=P[x]['title'],url=P[x]['url'],kind=P[x]['kind'],origin_group=P[x]['origin_group'],accessed=D,cache_stem=x,text_sha256=P[x]['text_sha256']) for x in sorted(r.used) if r.sid(x) not in have]
    for n,a in RE.items():
        for k,v in a['claims'].items():
            if k in by and v['verdict']=='agree' and not(n=='reread' and k in('GPN-I-001','UPN-I-009')): x=by[k]; x['review'].update(state='reviewed',wording_rev=x['wording_rev'],verdict='agree',ref=f'docs/ike/{i}/review.json#reread'); n=='reread2' and h(x,'reviewed',x['verdict'],x['verdict'],'좁힌 문장의 둘째 재검토 판정 agree','둘째 재검토 세션')
    d['revision']=2; d['revision_history'].append(dict(revision=2,date=D,what='비교 검토 반영. 조사한 자료와 보류 판정은 그대로'))
    json.dump(d,open(f,'w'),ensure_ascii=False,indent=1); print(i,ch)
CH={k:sorted(set(v)) for k,v in CH.items()}; json.dump(CH,open('build/ike_p2c/changed.json','w'))
