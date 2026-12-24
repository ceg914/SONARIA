# 두 악기가 함께 쓰는 틀. 악기별 주장은 viola.py, cello.py에 있다.
import json,re,hashlib,sys
from pathlib import Path
sys.path.insert(0,'docs/ike/tools'); import ike_validate as V
D='2026-12-24'
KR=dict(viola='비올라',cello='첼로'); PX=dict(viola='va_',cello='vc_'); CODE=dict(viola='VLA',cello='VCL')
SCI='scientific(C4 = 가운데 도)'; ST='C3 = 가운데 도(원문 c3=mid)'
BOWED='The bowed string family of the modern symphony orchestra consists of only four instruments: violin, viola, cello, and bass.'
RX=r'[^.]*\b(except|exception|unlike|cannot|not possible|impossible|not feasible|only on|however|viola|cello|cellos|celli)\b[^.]*\.'
INC={'vn_tor_left-hand-techniques':BOWED,'vn_tor_right-hand-techniques':BOWED,'vn_tor_alternative-timbres':BOWED,'vn_tor_string-basics':BOWED,'vn_st_02a':'a bowed stringed instrument such as a violin, a viola, a cello, or a double bass.','vn_mymt_strings':'Notice that the viola and cello are tuned to the same notes, except the cello is an octave lower.','vn_mymt_g7':'The viola and cello are tuned to the same notes, but the cello is an octave lower.','vn_wiki_Double_stop':'typically bowed on instruments such as a violin, viola, cello, or double bass','vn_st_02b':'d. Bass and Celli bows shorter'}
# RX가 찾은 문장을 모두 읽고 적은 결론(2026-12-24)
READ={'viola':{'vn_st_02b':'찾은 세 문장은 베이스와 첼로의 활이 짧다는 말, 물결 트레몰로 설명, 술 폰티첼로 설명이었다. 비올라를 뺀 문장은 없음','vn_tor_left-hand-techniques':'손 폭 4도는 바이올린을 두고 한 말. 비올라를 뺀 문장은 없음','vn_tor_right-hand-techniques':'한 활의 시간표는 바이올린과 비올라의 것. 비올라를 뺀 문장은 없음','vn_tor_alternative-timbres':'단3도를 건드리는 하모닉스는 첼로에서만 고려하라는 예외가 있음. 비올라를 뺀 다른 문장은 없음','vn_tor_string-basics':'더블베이스만 4도 조율이고 이조한다는 예외. 비올라를 뺀 문장은 없음','vn_st_02a':'비올라를 뺀 문장은 없음','vn_mymt_strings':'더블베이스만 4도 조율이라는 예외. 비올라를 뺀 문장은 없음','vn_mymt_g7':'비올라를 뺀 문장은 없음','vn_wiki_Double_stop':'비올라를 뺀 문장은 없음'},
'cello':{'vn_tor_left-hand-techniques':'첼로는 음 사이가 멀고 같은 자리에서 닿는 범위가 좁음, 네 음 동시 발음은 바이올린과 비올라만, 완전5도나 6도에 더 작은 음정이나 옥타브를 얹는 화음은 바이올린과 비올라의 이야기라는 예외가 있음','vn_tor_right-hand-techniques':'첼로 활은 더 짧아 한 활의 시간이 더 짧음, 시간표는 바이올린과 비올라의 것, 내림활이 오른쪽으로 움직인다는 예외가 있음','vn_tor_alternative-timbres':'5도를 건드리는 하모닉스는 첼로에서 불가능, 4도를 건드리는 하모닉스는 엄지 포지션이 필요, 단3도를 건드리는 하모닉스는 첼로만 고려라는 예외가 있음','vn_tor_string-basics':'더블베이스만 4도 조율이고 이조한다는 예외. 첼로를 뺀 문장은 없음','vn_st_02a':'첼로를 뺀 문장은 없음','vn_st_02b':'첼로와 베이스의 활이 더 짧다는 예외가 있음','vn_mymt_strings':'첼로를 뺀 문장은 없음','vn_mymt_g7':'첼로를 뺀 문장은 없음','vn_wiki_Double_stop':'첼로를 뺀 문장은 없음'}}
LAB=dict(vibrato='비브라토',triple_stop='세 음 화음',quadruple_stop='네 음 화음',legato='레가토',detache='데타셰',martele='마르텔레',staccato='스타카토',spiccato='스피카토',pizzicato='피치카토',left_hand_pizzicato='왼손 피치카토',snap_pizzicato='스냅 피치카토',bowed_tremolo='활 트레몰로',fingered_tremolo='손가락 트레몰로',natural_harmonics='자연 하모닉스',artificial_harmonics='인공 하모닉스',glissando='글리산도',portamento='포르타멘토',thumb_position='엄지 포지션')
phy,per,L='physical','performance','physical_limits.'
con=dict(nature='convention'); lim=dict(nature='limit'); ONE='insufficient_sources'
def held(why,need,**k): return dict(hold=why,need=need,**k)
class R:
    def __init__(s,i):
        s.i=i; s.k=KR[i]; s.p=PX[i]; s.C=[]; s.used=set(); s.BAD=[]; s.BOW={}; s.LOG=dict(exceptions={},counter=[]); s.cond_all={}
        s.TXT={f.stem:V.norm(f.read_text()) for f in sorted(Path(f'build/ike_bowed/{i}').glob('*.txt'))}
        s.P={p['stem']:p for p in json.load(open(f'docs/ike/{i}/source_pool.json'))['given']}
        t=V.norm(Path('build/ike_violin/txt/vn_intmus_transp.txt').read_text()); s.TXT['vn_intmus_transp']=t
        s.P['vn_intmus_transp']=dict(url='https://intmus.github.io/inttheory/12-reading-scores/a1-insttransandrange.html',title='Instrument Transposition and Range — Integrated Music Theory',kind='secondary',origin_group='intmus',text_sha256=hashlib.sha256(t.encode()).hexdigest())
        s.BL={a['question']:a['evidence'] for a in json.load(open(f'docs/ike/{i}/blind.json'))['answers']}
        s.VN={f.stem:V.norm(f.read_text()) for f in Path('build/ike_violin/txt').glob('vn_hug*.txt')}|{'vn_phil':V.norm(Path('build/ike_violin/txt/vn_phil.txt').read_text())}
    def sid(s,x): return 'SRC-'+re.sub(r'[^A-Z0-9]+','-',(x[3:] if x.startswith('vn_') else x).upper()).strip('-')
    def stem(s,x): return s.p+x if s.p+x in s.TXT else 'vn_'+x
    def ev(s,x,q,sup='yes',typ='sentence',fam=None,pc=None,note=None,by='research'):
        st=s.stem(x) if x not in s.TXT else x
        if fam is None: fam=st.startswith('vn_') and s.i not in q.lower() and not st.startswith(('vn_st_03a','vn_intmus'))
        if fam and sup=='yes' and st not in READ[s.i]: sup='partial'; note=note or '악기군 자료. 이 악기를 포함한다는 문장이나 예외를 확인하지 못해 승인 근거로 세지 않음'
        pos=s.TXT[st].find(V.norm(q)); (pos>=0 or s.BAD.append((st,q[:80]))); s.used.add(st)
        e=dict(source_id=s.sid(st),locator=f'본문 {pos}번째 글자부터',read='full',supports=sup,excerpt=q,excerpt_type=typ,found_by=by)
        if fam and sup=='yes':
            h=[m[0].strip() for m in re.finditer(RX,s.TXT[st],re.I)]; s.LOG['exceptions'][st]=dict(pattern=RX,hits=h,conclusion=READ[s.i][st])
            e['family_scope']=dict(family='활현악기',includes=INC[st],exceptions=f'찾은 말: except, exception, unlike, cannot, not possible, impossible, not feasible, only on, however, viola, cello / 범위: 이 문서 전체 / 결과: {len(h)}문장. {READ[s.i][st]}')
        if pc: e['pitch_convention']=pc
        dup=st.startswith((s.p+'hug',s.p+'phil')) and any(V.norm(q) in t for t in s.VN.values())
        if dup: note=((note+'. ') if note else '')+'바이올린 쪽에도 같은 문장이 있다'
        if note: e['note']=note
        return e
    def B(s,q,n,sup='yes',**k):
        b=s.BL[q][n]; st=b['file'].removesuffix('.txt'); return s.ev(st,b['excerpt'],sup,by='blind',fam=k.pop('fam',b['about']!=s.i),**k)
    def N(s,rx,words,res):
        h=[(k,x[max(0,m.start()-80):m.end()+80]) for k,x in s.TXT.items() for m in re.finditer(rx,x,re.I)]
        s.LOG['counter'].append(dict(pattern=rx,files=len(s.TXT),hits=[dict(file=k,text=t) for k,t in h],conclusion=res))
        return f'찾은 말: {words} / 범위: 받아 둔 본문 {len(s.TXT)}개 / 결과: {len(h)}곳. {res}'
    def c(s,layer,field,st,val,evs,nature='fact',scope=None,cond=(),hold=None,need=None,tech=None,notes=None,conf=(),cs=None,blind=None,bow=None):
        v='held' if hold else 'conditional' if cond else 'approved'
        d=dict(id=f'{CODE[s.i]}-I-{len(s.C)+1:03}',layer=layer,profile_field=field,tier=V.tier_for(layer,field,'v4'),claim_type='fact',nature=nature,statement=st.replace('{k}',s.k),scope=scope or f'현대 표준 어쿠스틱 {s.k}',basis='direct',premises=[],evidence=evs,conflicts=[dict(value=a,source=b,reason=r,resolved=z) for a,b,r,z in conf],verdict=v,approved_value=None if hold else val,conditions=list(cond),wording_rev=1,review=dict(state='unreviewed',wording_rev=0),history=[{'date':D,'type':'created','from':None,'to':v,'reason':'본 조사 1판','by':'본 조사 세션','criteria_version':'v4','cause':'none'}])
        if hold: d.update(hold_reason=hold,needed=need)
        if tech: d['technique']=tech
        if notes: d['notes']=notes
        if cs: d['counter_search']=cs
        if bow: s.BOW.setdefault(bow,[]).append(d['id'])
        if blind: d['review']['blind']=dict(question=blind,match='same',ref=f'docs/ike/{s.i}/blind.json')
        s.C.append(d); return d
    def save(s,rev=1,hist=None):
        assert not s.BAD,s.BAD
        i=s.i; src=[dict(source_id=s.sid(x),title=s.P[x]['title'],url=s.P[x]['url'],kind=s.P[x]['kind'],origin_group=s.P[x]['origin_group'],accessed=s.P[x].get('accessed',D),cache_stem=x,text_sha256=s.P[x]['text_sha256']) for x in sorted(s.used)]
        cap=[dict(technique=x['technique'],label=LAB[x['technique']],instrument_claim=x['id'],patch_claim=None,engine_claim=None,instrument='unknown' if x['verdict']=='held' else 'yes',patch='unknown',engine='unknown',usable='unknown',note='음원 확인은 patch/ 폴더의 데이터에서 따로 한다') for x in s.C if 'technique' in x]
        froz={f:hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in(f'docs/ike/{i}/blind.json',f'docs/ike/{i}/blind_questions.json',f'docs/ike/{i}/source_pool.json')}
        old=json.load(open('docs/ike/violin/research.json'))
        d={**{k:v for k,v in old.items() if k in('schema','criteria_version')},'instrument':i,'profile_id':f'profile.{i}.modern_acoustic','default_subject':f'현대 표준 어쿠스틱 {s.k}(네 줄, 표준 조율, 현대 활)','revision':rev,'revision_history':hist or [dict(revision=1,date=D,what='본 조사 1판. 비교 검토 전')],'baseline':{**old['baseline'],'frozen':froz} if 0 else {**old['baseline'],'frozen_files':froz if isinstance(old['baseline']['frozen_files'],dict) else [dict(path=k,sha256=v) for k,v in froz.items()]},'sources':src}
        for k in old:
            if k not in d and k not in('claims','capability','capabilities','limitations'): d[k]=old[k] if not isinstance(old[k],(list,dict)) else type(old[k])()
        d['limitations']=old['limitations'][:2]+['read: full은 받아 둔 문서 본문에서 인용문을 확인했다는 뜻이다. 문서를 처음부터 끝까지 읽었다는 뜻이 아니다','Hugill의 비올라·첼로 쪽 문장 가운데 상당수는 바이올린 쪽과 글자까지 같다. 근거마다 note에 적었다','실제 악기로 시험하지 않았다']
        d['capability_matrix']=cap; d['subject_terms']=[i]+(['violas'] if i=='viola' else ['cellos','violoncello','celli']); d['baseline']['git_commit']='5aeb329'; d['claims']=s.C
        json.dump(d,open(f'docs/ike/{i}/research.json','w'),ensure_ascii=False,indent=1); json.dump(dict(date=D,note='반대 근거와 악기군 예외를 찾은 검색의 결과 전체. 결론은 나온 문장을 읽고 적었다',**s.LOG),open(f'docs/ike/{i}/counter_search_log.json','w'),ensure_ascii=False,indent=1)
        json.dump(s.BOW,open(f'build/ike_p2b/bow_{i}.json','w')); n=lambda v:sum(x['verdict']==v for x in s.C); print(i,len(s.C),'승인',n('approved'),'조건부',n('conditional'),'보류',n('held'),'자료',len(src),'같은 문장 근거',sum('같은 문장' in e.get('note','') for x in s.C for e in x['evidence']),'/',sum(len(x['evidence']) for x in s.C))
def shared(r):
    """두 악기에서 같은 뜻으로 묻는 연주법. 근거는 그 악기의 쪽과, 예외를 읽은 악기군 자료다."""
    ev,c,B=r.ev,r.c,r.B; TL,TR,TA='vn_tor_left-hand-techniques','vn_tor_right-hand-techniques','vn_tor_alternative-timbres'
    c(per,'techniques','레가토는 이음줄 안의 음들을 한 활에 끊지 않고 잇는 연주법이다.','가능',[ev('hug_bowing','slurred notes played in a single bow, without breaks.'),*([ev('vn_st_02b','Notated by a slur over all notes to be performed in a single bow.')] if r.i=='cello' else [ev('vn_wiki_Double_stop','Playing four notes at once is almost impossible.','no')][:0]),ev(TR,'Long slurs that cannot be played in one bow direction, at a given dynamic and tempo, should not be notated with a slur.','partial')],tech='legato',bow='BOW-07',**({} if r.i=='cello' else held(ONE,'비올라나 비올라를 포함한 악기군의 레가토를 말하는 다른 단체의 자료')))
    c(per,'techniques','데타셰는 음마다 활의 방향을 바꾸어 따로 켜는 연주법이다.','가능',[ev('hug_bowing','Separated notes, played with separate bows.'),ev(TR,'A continual alternation between down- and up-')],tech='detache',bow='BOW-07')
    c(per,'techniques','마르텔레는 강한 악센트로 시작해 다음 음과 사이를 떼는 연주법이다.','가능',[ev('hug_bowing','Also indicated by accents. In a single bow, but very separated notes.'),ev(TR,'Instead, it rests directly on the string, and is suddenly tugged, creating a strong accent.')],tech='martele',conf=[('한 활 안에서 뗀 음','Hugill','자료마다 음마다 활을 바꾸는지를 다르게 적는다. 문장은 그 점을 말하지 않는다',True)],bow='BOW-07')
    c(per,'techniques','스피카토는 활을 줄에서 튀겨 짧은 음을 내는 연주법이다.','가능',[ev('hug_bowing','Played ="off-the-string", i.e. bounced bow.'),ev(TR,'Spiccato articulations are produced by rebounding the bow off-the-string')],tech='spiccato',bow='BOW-07')
    c(per,'techniques','피치카토는 활 대신 손가락으로 줄을 뜯는 연주법이다.','가능',[ev('hug_plucking','Plucking the string, as opposed to bowing (arco).'),ev('vn_mymt_g7','Pizzicato (or pizz.) is an instruction to pluck the string with a finger, rather than the normal method of using the bow.'),ev(TA,'Pizzicato normally involves plucking the string with the flesh of fingers on the right hand.')],tech='pizzicato',bow='BOW-09')
    c(per,'techniques','스냅(바르톡) 피치카토는 줄을 당겼다 놓아 지판에 부딪히게 하는 연주법이다.','가능',[ev('hug_plucking',"allowing it to 'snap' sharply against the fingerboard."),],tech='snap_pizzicato',**held(ONE,'이 악기나 활현악기 전체의 스냅 피치카토를 말하는 다른 단체의 자료'))
    c(per,L+'pizz_speed','피치카토는 ♩=84의 16분음표보다 빠르게 쓰지 않는 것이 좋다.',None,[ev(TA,'as a rule of thumb, don’t write pizzicato sixteenth notes faster than q=84.')],**con,**held(ONE,'뜯는 빠르기를 말하는 다른 단체의 자료'))
    c(per,'techniques','활 트레몰로는 활을 짧고 빠르게 오가며 같은 음을 되풀이하는 연주법이다.','가능',[ev('hug_bowing','is a very rapid alternation of up and down bows.'),ev('vn_mymt_g7','is a shimmering effect created by quickly alternating between up and down bows.')],tech='bowed_tremolo',bow='BOW-09')
    c(per,'techniques.sul_ponticello','술 폰티첼로는 브리지 가까이, 술 타스토는 지판 위를 긋는 연주법이다.',{'sul_ponticello':'브리지 가까이','sul_tasto':'지판 위'},[ev('hug_bowing','Bowed near the bridge.'),ev('hug_bowing','Bowed over the fingerboard.'),ev(TA,'By bowing near the bridge, an eerie, scratchy, glassy tone emerges.'),ev(TA,'Bowing over the fingerboard results in a soft, fuzzy, almost flutelike tone.')],bow='BOW-09')
    c(per,'techniques.col_legno','콜 레뇨는 활털 대신 활대를 쓴다. 활대로 치는 것이 battuto, 긋는 것이 tratto다.',{'battuto':'침','tratto':'그음'},[ev('hug_bowing',"= hit with the wood of the bow"),ev('hug_bowing',"= drag wood of the bow across the string(s)."),ev(TA,'Bowing with the wood creates a frail, eerie tone that is possible only at soft dynamics.',)],bow='BOW-09',notes='TOR은 긋는 쪽(Bowing with the wood)만 근거로 쓴다. 치는 쪽은 Striking the strings with the wood로 따로 적는다')
    c(per,'techniques.mute_time','약음기를 달고 떼는 데 몇 초를 비워 둔다. Hugill은 5초쯤을 권한다.',{'seconds_about':5},[ev('hug_muteharmonics','It is usually best to allow about 5 seconds for players to put on or remove a mute.'),ev(TA,'leave at least four seconds of silence to enable a player to attach the mute, and two seconds to remove the mute.')],**con,bow='BOW-14')
    c(per,'techniques.bow_direction','내림활은 강박에, 올림활은 여린박에 흔히 쓴다.',{'down':'강박','up':'여린박'},[ev('hug_bowing','Strong, and therefore used often on downbeats.'),ev('hug_bowing','sound than down bow, and therefore used often on upbeats.' if False else 'and therefore used often on upbeats.'),ev(TR,'Since downbeats are normally stressed metrically, playing a down- bow at the beginning of a measure is most idiomatic.'),ev(TR,'Up-beats are usually executed with up-bows, while downbeats are played with down-bows.')],**con,bow='BOW-12')
    c(per,L+'slur_capacity','한 활에 이어 켤 수 있는 양은 빠르기와 셈여림에 따라 달라진다.','빠르기와 셈여림에 따름',[ev(TR,'Though a fair question, many variables affect the answer, including the tempo, duration of pitches, and dynamics.')]+([ev('vn_st_02b','c. limit on number of slurred notes d. Bass and Celli bows shorter'),ev(TR,'their bows are shorter than those used for other string instruments. This means they can play even fewer seconds per bow at a given dynamic level.')] if r.i=='cello' else []),**con,**(dict(cond=['첼로 활은 바이올린·비올라 활보다 짧아 같은 셈여림에서 한 활의 시간이 더 짧다','몇 초인지는 정하지 않는다']) if r.i=='cello' else held(ONE,'같은 말을 하는 다른 단체의 자료')),bow='BOW-08')
    c(per,L+'slur_across','이웃하지 않은 줄의 두 음은 이음줄로 잇지 않는다.',None,[ev(TR,'In this case, the bow will need to be lifted or stopped to move to the other string.')],**con,**held(ONE,'같은 말을 하는 다른 단체의 자료'))
    c(per,'timbre.open_string','개방현은 짚은 음과 음색이 다르다. 관현악 연주자는 드러나는 선율에서 개방현을 피하는 편이다.',None,[ev(TL,'yet orchestral players tend to avoid open strings in exposed'),ev(TL,'Because their timbre is substantially different, and vibrato cannot be applied to these notes, they tend to stick out in melodic passages.')],**con,**held(ONE,'같은 말을 하는 다른 단체의 자료'),bow='BOW-06')
    c(per,L+'open_vibrato','개방현에는 비브라토를 걸 수 없다.',None,[ev(TA,'Vibrato cannot be applied to open strings','partial',note='활현악기 전체를 말함. 한계라서 악기군 자료로 세지 않음(4판 3-2)'),ev('hug_lefthand','It is possible to execute vibrato on open strings, but this is not normally done unless specifically requested.','no')],**lim,**held('unresolved_conflict','어떤 방법을 비브라토로 보는지 밝히는 자료',conf=[('가능하지만 보통 하지 않는다','Hugill','자료가 서로 반대다',False)]))
    c(per,'techniques','글리산도는 손가락을 줄 위에서 미끄러뜨려 음높이를 이어 바꾸는 연주법이다.','가능',[ev('hug_lefthand','A continuous slide in pitch.'),ev('vn_st_02a','Slide finger on string')],tech='glissando')
    c(per,'techniques','포르타멘토는 두 음을 잇는 표현으로 쓰는 미끄러짐이다.','가능',[ev('hug_lefthand','A slide from one pitch to another'),ev(TA,'Sliding into a pitch for expressive purposes, is similar to a glissando')],**con,tech='portamento')
    c(per,L+'gliss_across','글리산도가 줄을 바꾸면 그 자리에서 소리가 끊긴다. 이어지는 글리산도는 한 줄 안에서 낸다.',None,[ev(TA,'There will be breaks in the glissando as the player switches strings')],**con,**held(ONE,'같은 말을 하는 다른 단체의 자료'))
    c(per,'techniques','손가락 트레몰로는 온음보다 넓은 두 음을 트릴처럼 빠르게 번갈아 내는 연주법이다.','가능',[ev('hug_lefthand','A trill between two notes more than a tone apart.'),ev(TA,'Fingered tremolos quickly oscillate between two pitches, resembling trills.')],tech='fingered_tremolo')
    c(per,L+'position','포지션은 손을 옮기지 않고 닿는 음들의 범위다. 높은 포지션일수록 음정을 맞추기 어렵다.',None,[ev(TL,'The notes that can be reached without moving the location of the hand on the fingerboard constitute a position.'),ev(TL,'Pitches in higher positions are generally more difficult to play in tune than those in lower')],**con,**held(ONE,'이 악기나 활현악기 전체의 포지션을 말하는 다른 단체의 자료'))
    c(phy,L+'position_spacing','손이 지판 위쪽으로 갈수록 음 사이의 간격이 좁아진다.',None,[ev(TL,'Pitches get closer together as the hand moves higher on the fingerboard')]+([ev('vc_wiki','The closer towards the bridge the note is, the smaller the oscillation needed to create the effect.','partial',note='간격을 곧바로 말한 문장은 아님')] if r.i=='cello' else []),**held(ONE,'같은 말을 하는 다른 단체의 자료'),bow='BOW-04')
    c(per,L+'stopped_fifth','두 줄을 모두 짚는 완전5도는 한 손가락으로 두 줄을 눌러야 해서 음정을 맞추기 어렵다.',None,[ev(TL,'The most difficult double stop to play in tune on violin, viola, and cello is the perfect fifth, since it requires both pitches to be stopped with the same finger',fam=False)],**con,**held(ONE,'같은 말을 하는 다른 단체의 자료'))
    c(per,L+'open_double_stop','겹음에 개방현이 들어 있으면 연주하기 쉽다.','개방현이 든 겹음이 쉬움',[ev(TL,'Double stops that include one or two open strings are easy to play.')]+([ev('hug_chords','Check fingerings, and use open strings wherever possible.')] if r.i=='viola' else []),**con,**({} if r.i=='viola' else held(ONE,'첼로 겹음에서 개방현의 쓰임을 말하는 다른 단체의 자료')))
    c(per,'section_use.divisi','합주 파트에 적은 화음은 보통 나누어(divisi) 연주한다.','div.',[ev('hug_chords',DIV[r.i]),ev('vn_mymt_strings','“divisi/div.” = instrumental section divided into two parts')],**con,bow='BOW-13')
DIV=dict(viola='Remember that a viola section will play chords divisi unless otherwise instructed.',cello='chords written for an orchestral section will usually be played divisi')
