# 세 데이터(piano, grand_piano, upright_piano)가 함께 쓰는 틀
import json,re,hashlib,sys
from pathlib import Path
sys.path.insert(0,'docs/ike/tools'); import ike_validate as V
D='2026-12-24'; phy,per='physical','performance'; L='physical_limits.'
KR=dict(piano='피아노',grand_piano='그랜드 피아노',upright_piano='업라이트 피아노'); CODE=dict(piano='PNO',grand_piano='GPN',upright_piano='UPN')
SUB=dict(piano='현대 표준 어쿠스틱 피아노(그랜드와 업라이트에 함께 해당하는 것)',grand_piano='현대 그랜드 피아노',upright_piano='현대 업라이트(수직형) 피아노')
TERMS=dict(piano=['piano','pianos','keyboard'],grand_piano=['grand','grands'],upright_piano=['upright','uprights','vertical','verticals'])
con=dict(nature='convention'); lim=dict(nature='limit'); ONE='insufficient_sources'
LAB=dict(sustain_pedal='서스테인(댐퍼) 페달',half_pedal='반 페달',legato_pedal='페달 갈아 밟기',soft_pedal='소프트(왼쪽) 페달',trill='트릴',legato='레가토',staccato='스타카토',arpeggio='아르페지오와 음계의 엄지 옮김',rolled_chord='펼친 화음',repeated_notes='빠른 반복음',una_corda='우나 코르다(액션을 옆으로 옮김)',sostenuto='소스테누토',half_blow='해머를 줄 가까이 옮기는 소프트 페달',practice_pedal='머플러(연습) 페달')
TXT={f.stem:V.norm(f.read_text()) for f in sorted(Path('build/ike_p2c/txt').glob('*.txt'))}
P={p['stem']:p for p in json.load(open('docs/ike/common/piano_source_pool.json'))['given']}
TXT={k:v for k,v in TXT.items() if k in P}
def held(why,need,**k): return dict(hold=why,need=need,**k)
class R:
    def __init__(s,i): s.i=i; s.C=[]; s.used=set(); s.BAD=[]; s.LOG=[]; s.PIA={}; s.BL={(q,e['file'][:-4],e['excerpt']) for f in('piano','grand_piano') for a in json.load(open(f'docs/ike/{f}/blind.json'))['answers'] for q in [a['question']] for e in a['evidence']}
    def sid(s,x): return 'SRC-'+re.sub(r'[^A-Z0-9]+','-',x.upper()).strip('-')
    def ev(s,st,q,sup='yes',typ='sentence',pc=None,note=None,fam=None):
        pos=TXT[st].find(V.norm(q)); (pos>=0 or s.BAD.append((st,q[:90]))); s.used.add(st)
        e=dict(source_id=s.sid(st),locator=f'본문 {pos}번째 글자부터',read='full',supports=sup,excerpt=q,excerpt_type=typ,found_by='blind' if any(k==st and (V.norm(q) in V.norm(x) or V.norm(x) in V.norm(q)) for _,k,x in s.BL) else 'research')
        if pc: e['pitch_convention']=pc
        if note: e['note']=note
        if fam: e['family_scope']=fam
        return e
    def N(s,rx,words,res,within=None):
        h=[(k,x[max(0,m.start()-80):m.end()+80]) for k,x in TXT.items() for m in re.finditer(rx,x,re.I)]
        s.LOG.append(dict(pattern=rx,files=len(TXT),count=len(h),hits=[dict(file=k,text=t) for k,t in h[:12]],conclusion=res))
        return f'찾은 말: {words} / 범위: 받아 둔 본문 {len(TXT)}개 / 결과: {len(h)}곳. {res}'
    def c(s,layer,field,st,val,evs,nature='fact',scope=None,cond=(),hold=None,need=None,tech=None,notes=None,conf=(),cs=None,blind=None,pia=None):
        v='held' if hold else 'conditional' if cond else 'approved'
        d=dict(id=f'{CODE[s.i]}-I-{len(s.C)+1:03}',layer=layer,profile_field=field,tier=V.tier_for(layer,field,'v4'),claim_type='fact',nature=nature,statement=st,scope=scope or SUB[s.i],basis='direct',premises=[],evidence=evs,conflicts=[dict(value=a,source=b,reason=r,resolved=z) for a,b,r,z in conf],verdict=v,approved_value=None if hold else val,conditions=list(cond),wording_rev=1,review=dict(state='unreviewed',wording_rev=0),history=[{'date':D,'type':'created','from':None,'to':v,'reason':'본 조사 1판','by':'본 조사 세션','criteria_version':'v4','cause':'none'}])
        if hold: d.update(hold_reason=hold,needed=need)
        if tech: d['technique']=tech
        if notes: d['notes']=notes
        if cs: d['counter_search']=cs
        if pia: s.PIA.setdefault(pia,[]).append(d['id'])
        if blind: d['review']['blind']=dict(question=blind,match='same',ref=f'docs/ike/{s.i}/blind.json')
        s.C.append(d); return d
    def save(s,rev=1,hist=None):
        assert not s.BAD,s.BAD
        i=s.i; src=[dict(source_id=s.sid(x),title=P[x]['title'],url=P[x]['url'],kind=P[x]['kind'],origin_group=P[x]['origin_group'],accessed=D,cache_stem=x,text_sha256=P[x]['text_sha256']) for x in sorted(s.used)]
        cap=[dict(technique=x['technique'],label=LAB[x['technique']],instrument_claim=x['id'],patch_claim=None,engine_claim=None,instrument='unknown' if x['verdict']=='held' else 'yes',patch='unknown',engine='unknown',usable='unknown',note='음원과 엔진의 확인은 patch/ 폴더의 데이터에서 따로 한다') for x in s.C if 'technique' in x]
        froz={f:hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in(f'docs/ike/{i}/blind.json',f'docs/ike/{i}/blind_questions.json','docs/ike/common/piano_source_pool.json')}
        d=dict(schema='ike.claims.v2',criteria_version='v4',instrument=i,profile_id=f'profile.{i}.modern_acoustic',default_subject=SUB[i],revision=rev,revision_history=hist or [dict(revision=1,date=D,what='본 조사 1판. 비교 검토 전')],baseline=dict(frozen_files=froz,git_commit='fa370e4'),sources=src,subject_terms=TERMS[i],limitations=['조사·블라인드·비교 검토가 모두 같은 Claude 모델이라 같은 방향의 오류가 남을 수 있다','네트워크에서 열리는 사이트의 자료만 보았다. 교본과 관현악법 책의 원문은 읽지 못했다','read: full은 받아 둔 문서 본문에서 인용문을 확인했다는 뜻이다. 문서를 처음부터 끝까지 읽었다는 뜻이 아니다','실제 악기로 시험하지 않았다'],capability_matrix=cap,claims=s.C)
        json.dump(d,open(f'docs/ike/{i}/research.json','w'),ensure_ascii=False,indent=1); json.dump(dict(date=D,note='반대 근거를 찾은 검색. 결론은 나온 문장을 읽고 적었다',counter=s.LOG),open(f'docs/ike/{i}/counter_search_log.json','w'),ensure_ascii=False,indent=1)
        n=lambda v:sum(x['verdict']==v for x in s.C); print(i,len(s.C),'승인',n('approved'),'조건부',n('conditional'),'보류',n('held'),'자료',len(src))
