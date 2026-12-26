# 더블베이스 주장 데이터의 틀(p2e2_build/lib.py를 옮김)
import json,re,hashlib,sys
from pathlib import Path
sys.path.insert(0,'docs/ike/tools'); import ike_validate as V
D='2026-12-26'; phy,per='physical','performance'; L='physical_limits.'
KR=dict(double_bass='더블베이스'); CODE=dict(double_bass='DBS'); PID=dict(double_bass='profile.double_bass.orchestral_4_string')
SUB=dict(double_bass='표준 관현악 4현 더블베이스(표준 조율, 익스텐션 없음)')
TERMS=dict(double_bass=['double bass','double basses','double-bass','bass','basses','contrabass','bassist','bassists','string','strings'])
con=dict(nature='convention'); lim=dict(nature='limit'); ONE='insufficient_sources'
LAB=dict(arco='아르코',legato='레가토',detache='데타셰',staccato='스타카토',spiccato='스피카토',martele='마르텔레',tremolo='활 트레몰로',fingered_tremolo='손가락 트레몰로',trill='트릴',pizzicato='피치카토',snap_pizzicato='스냅 피치카토',left_hand_pizzicato='왼손 피치카토',glissando='글리산도',portamento='포르타멘토',vibrato='비브라토',natural_harmonics='자연 하모닉스',artificial_harmonics='인공 하모닉스',double_stop='겹음',mute='약음기',sul_ponticello='술 폰티첼로',sul_tasto='술 타스토',col_legno='콜 레뇨',thumb_position='엄지 포지션',slap='슬랩·워킹 베이스')
TXT={f.stem:V.norm(f.read_text()) for f in sorted(Path('build/ike_bass/txt').glob('*.txt'))}
P={p['stem']:p for p in json.load(open('docs/ike/double_bass/source_pool.json'))['given']}
TXT={k:v for k,v in TXT.items() if k in P}
def held(why,need,**k): return dict(hold=why,need=need,**k)
class R:
    def __init__(s,i): s.i=i; s.C=[]; s.used=set(); s.BAD=[]; s.LOG=[]; s.PIA={}; s.BL={(q,e['file'][:-4],e['excerpt']) for f in(i,) for a in json.load(open(f'docs/ike/{f}/blind.json'))['answers'] for q in [a['question']] for e in a['evidence']}
    def sid(s,x): return 'SRC-'+re.sub(r'[^A-Z0-9]+','-',x.upper()).strip('-')
    def ev(s,st,q,sup='yes',typ='sentence',pc=None,note=None,fam=None):
        pos=TXT[st].find(V.norm(q),TXT[st].find('Contrabass (doublebass)') if st=='st_03a' else 0); (pos>=0 or s.BAD.append((st,q[:90]))); s.used.add(st)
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
        i=s.i; src=[dict(source_id=s.sid(x),title=P[x]['title'],url=P[x]['url'],kind=P[x]['kind'],origin_group=P[x]['origin_group'],accessed=D,**({'permalink':P[x]['permalink']} if 'permalink' in P[x] else {}),cache_stem=x,text_sha256=P[x]['text_sha256']) for x in sorted(s.used)]
        cap=[dict(technique=x['technique'],label=LAB[x['technique']],instrument_claim=x['id'],patch_claim=None,engine_claim=None,instrument='unknown' if x['verdict']=='held' else 'yes',patch='unknown',engine='unknown',usable='unknown',note='음원과 엔진의 확인은 patch/ 폴더의 데이터에서 따로 한다') for x in s.C if 'technique' in x]
        froz={f:hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in(f'docs/ike/{i}/blind.json',f'docs/ike/{i}/blind_questions.json','docs/ike/double_bass/source_pool.json')}
        d=dict(schema='ike.claims.v2',criteria_version='v4',instrument=i,profile_id=PID[i],default_subject=SUB[i],revision=rev,revision_history=hist or [dict(revision=1,date=D,what='본 조사 1판. 비교 검토 전')],baseline=dict(frozen_files=froz,git_commit='3d9bafe'),sources=src,subject_terms=TERMS[i],limitations=['조사·블라인드·비교 검토가 모두 같은 Claude 모델이라 같은 방향의 오류가 남을 수 있다','네트워크에서 열리는 사이트의 자료만 보았다. Stevens의 약음기·트릴·정량 트레몰로 문장은 Hugill과, 겹음 정의는 위키백과와 같아 독립 출처로 세지 않았다(source_overlap.json). 교본과 관현악법 책의 원문은 읽지 못했다','read: full은 받아 둔 문서 본문에서 인용문을 확인했다는 뜻이다. 문서를 처음부터 끝까지 읽었다는 뜻이 아니다','실제 악기로 시험하지 않았다'],capability_matrix=cap,claims=s.C)
        json.dump(d,open(f'docs/ike/{i}/research.json','w'),ensure_ascii=False,indent=1); json.dump(dict(date=D,note='반대 근거를 찾은 검색. 결론은 나온 문장을 읽고 적었다',counter=s.LOG),open(f'docs/ike/{i}/counter_search_log.json','w'),ensure_ascii=False,indent=1)
        n=lambda v:sum(x['verdict']==v for x in s.C); print(i,len(s.C),'승인',n('approved'),'조건부',n('conditional'),'보류',n('held'),'자료',len(src))
