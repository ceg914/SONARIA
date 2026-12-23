import io,contextlib,json,copy
with contextlib.redirect_stdout(io.StringIO()): exec(open('build/ike_p2a/research.py').read())
CMP=json.load(open('build/ike_p2a/cmp.json')); CMP=CMP.get('answer',CMP)
by={x['id']:x for x in C}; REF='docs/ike/violin/review.json#comparison'; changed={'VLN-I-052'}
def h(x,t,fr,to,why,who='본 조사 세션(조정)',cause='none',**k): x['history'].append({'date':D,'type':t,'from':fr,'to':to,'reason':why,'by':who,'criteria_version':'v4','cause':cause,**k})
for x in C:
    v=CMP['claims'][x['id']]['verdict']; h(x,'reviewed',x['verdict'],x['verdict'],f'비교 검토 판정 {v}(1판 문장)','비교 검토 세션')
    if v=='agree': x['review'].update(state='reviewed',wording_rev=1,verdict='agree',ref=REF)
def edit(n,why,st=None,verdict=None,add=(),drop=None,cause='new_evidence',**kw):
    x=by[f'VLN-I-{n:03}']; old=x['verdict']; same=st is None and verdict is None and not kw
    if add or drop is not None:
        if drop is not None: x['evidence']=[e for i,e in enumerate(x['evidence']) if i not in drop]
        x['evidence']+=list(add); h(x,'evidence_added',old,old,why,cause='new_evidence')
    if not same:
        prev=x['statement']; x['wording_rev']+=1; changed.add(x['id'])
        if st: x['statement']=st
        for k,val in kw.items(): x[k]=val
        h(x,'restated',old,old,why,cause=cause,previous_statement=prev)
        if verdict and verdict!=old: x['verdict']=verdict; h(x,'status_change',old,verdict,why,cause=cause)
        for k in('verdict','ref'): x['review'].pop(k,None)
        x['review'].update(state='unreviewed',wording_rev=0)
        if x['verdict']!='held': x.pop('hold_reason',None); x.pop('needed',None)
G='error_found'
edit(5,'비교 검토 메모: 개방현이 그 줄의 가장 낮은 음이라는 문장을 더함',add=[ev(S+'mymt_strings','The note produced by the open string is the lowest note possible on that string','partial',note='현악기 전체를 말함')])
edit(6,'비교 검토가 그림을 받지 못해 보류로 봄. 그림을 주고 다시 확인한다. 한계가 아니라는 말을 값에 적음',approved_value={'midi':100,'note':'E7','meaning':'낼 수 있다고 확인된 음. 최고 한계가 아님'},cause=G)
edit(11,'비교 검토: 이어 낼 수 있다는 근거를 더하고, 값 2가 최대 음 수가 아니라고 적음',add=[ev(S+'unsw','two notes simultaneously on two adjacent open strings')],conditions=['두 음이 서로 다른 줄에 놓이고 한 손 자리에서 짚일 때','값 2는 이어 낼 수 있는 음의 수다. 최대 음 수가 아니다. 세 음은 VLN-I-032, 네 음은 VLN-I-033을 따른다'],cause=G)
edit(14,'비교 검토가 찾은 둘째 단체의 근거로 보류를 풂',verdict='approved',approved_value={'semitones_about':5},scope='보통 크기의 손. 손을 늘려 잡는 경우는 뺀다',add=[ev(S+'wiki_Playing_the_violin','in first position, the first finger placed on the E-string gives an F♯; from this position, the second finger can play a G or a G♯, the third finger an A, and - as previously mentioned - the fourth a B',note='F♯에서 B까지 반음 5개')])
edit(18,'비교 검토: 쉽다고 말한 단체는 TOR 하나다. 두 단체가 함께 말하는 데까지 줄이고 조건을 적음',st='개방현이 든 겹음은 다른 한 음을 이웃한 줄에서 잡을 수 있으면 거의 모든 음정이 가능하다.',approved_value='이웃한 줄에서 잡히면 거의 모든 음정이 가능',nature='fact',drop={0,1},add=[ev(S+'tor_left-hand-techniques','almost any interval between the two notes is possible, provided that the non-open string pitch is available on an adjacent string',fam=True),ev(S+'st_03a','1. any single note on a string different from and adjacent to open string')],notes='이런 겹음이 쉽다는 말은 TOR 한 곳에만 있다',cause=G)
edit(19,'비교 검토가 찾은 근거로 보류를 풂',verdict='approved',approved_value={'first_finger_above_open':2},scope='표준 조율의 기본 자리. 첫째 손가락을 반음 낮춰 짚는 경우와 반 포지션은 뺀다',add=[ev(S+'yam_play003',"Let's start practicing by accurately pressing the B note on the A string with the number 1 finger and the hand in the first position.",note='A현의 B는 개방현보다 반음 2개 위'),ev(S+'wiki_Playing_the_violin','in first position, the first finger placed on the E-string gives an F♯',note='E현의 F♯은 개방현보다 반음 2개 위')])
x=by['VLN-I-020']; x['evidence'][1]['supports']='partial'; x['evidence'][1]['note']='이동이 중요한 기술이라는 말. 쉬움을 견주지 않음'
edit(20,'비교 검토: 더 쉽다고 말한 단체는 TOR 하나다',verdict='held',approved_value=None,hold_reason='insufficient_sources',needed='포지션 이동이 어렵다고 말하는 다른 단체의 자료',cause=G)
edit(21,'비교 검토: 대체로라는 말과 7이라는 숫자의 출처를 적음',st='높은 포지션일수록 대체로 음정을 맞추기 어렵다. Stevens는 제7포지션 위를 위험하다고 한다.',approved_value={'harder_when_higher':True,'stevens_caution_above_position':7},cause=G)
edit(26,'비교 검토 메모: 개방현을 피한다는 둘째 단체의 근거를 더함',add=[ev(S+'wiki_Violin','violinists will often use a string crossing or shift of position to allow them to avoid the change of timbre introduced by an open string')])
edit(30,'비교 검토: 같은 자리를 그을 때라는 조건을 적음',scope='활이 닿는 자리가 같을 때',cause=G)
edit(31,'비교 검토: Hugill의 바이올린 쪽도 같은 말을 하므로 조건을 지우고 승인으로 올림',verdict='approved',conditions=[],add=[ev(S+'hug_bowing','bowed at the frog. Works best loud.'),ev(S+'hug_bowing','bowed at the point. Good for delicate effects.')])
edit(32,'비교 검토: 늘 함께 울리는 것처럼 읽힘',st='활로 켜는 세 음 화음은 세게 켤 때만 잠깐 함께 울릴 수 있고, 보통은 펼쳐서 낸다.',add=[ev(S+'tor_left-hand-techniques','For all the pitches to sound at the same time, the less common method, the dynamic must be forte or higher, and the pitches can only be held for no more than approximately a half a second.',fam=True),ev(S+'mymt_g7','A triple-stop chord is normally played in an arpeggiated manner, starting at the lowest note.')],cause=G)
edit(35,'비교 검토 메모: Hugill과 Stevens의 문구가 비슷해 TOR을 더함',add=[ev(S+'tor_right-hand-techniques','For strings, all of the notes under one slur will be played without a change in bow direction.',fam=True)])
edit(37,'비교 검토: 표는 최대 시간의 어림이다',st='한 활이 이어질 수 있는 최대 시간은 어림으로 pp 10~15초 이상, p 8~12초, mp 6~9초, mf 4~8초, f 2~5초, ff 1~3초다.',cause=G)
edit(40,'비교 검토: 활 방향에 대한 말이 갈린다고 적음',conflicts=[dict(value='한 활 안에서 켬',source='SRC-HUG-BOWING',reason='Hugill은 한 활에 켠다고, TOR은 이음줄 없는 음에 쓴다고 한다. 문장은 활 방향을 말하지 않으므로 그대로 쓴다',resolved=True)],cause=G)
edit(44,'비교 검토: 바로 다음 문장의 예외를 더함',st='내림활은 강박에, 올림활은 여린박에 흔히 쓴다. 숙련된 연주자는 둘을 거의 구별되지 않게 켤 수 있지만, 특히 무거운 어택에는 내림활을 쓴다.',approved_value={'down':'강박, 무거운 어택','up':'여린박'},add=[ev(S+'phil','However, when a particularly heavy attack is required there is no substitute for a strong downbow.')],cause=G)
edit(46,'비교 검토가 찾은 둘째 단체의 근거로 보류를 풂',verdict='approved',approved_value='가능(주의해서 씀)',add=[ev(S+'wiki_Playing_the_violin','Violinists may also pluck a string with their left hand, denoted on written music as a "+" symbol above the note desired.')])
edit(50,'비교 검토 메모: 짧게 오간다는 근거를 더함',add=[ev(S+'st_02b','created by moving the bow back and forth in very short strokes extremely rapidly',fam=True)])
edit(52,'비교 검토: UNSW 인용문을 배음표로 바꿈',drop={2},add=[ev(S+'unsw3','octave 1/2 2 octave fifth 1/3 3 twelfth fourth 1/4 4 double octave major third 1/5 5 seventeenth minor third 1/6 6 nineteenth','yes','table_value',fam=True,note='줄 일반의 표. 개방현 위의 음정')])
edit(54,'비교 검토: 완전5도 건드리기가 아마추어에게 위험하다는 말을 적음',scope='완전5도 건드리기는 전문 연주자에게는 되지만 아마추어에게는 위험하다고 한다(Stevens)',cause=G)
edit(55,'비교 검토: 위험하고 덜 맑다는 말을 적음',st='장3도 위를 건드리는 인공 하모닉스는 두 옥타브+장3도 위의 음이 난다. 드물게 쓰고, Stevens는 위험하고 덜 맑다고 한다.',cause=G)
edit(60,'비교 검토: 두 단체의 값을 나누어 적음',st='약음기를 달거나 뗄 때마다 몇 초를 비워 둔다. Hugill은 각각 5초쯤, TOR은 달 때 적어도 4초, 뗄 때 2초를 권한다.',approved_value={'hugill_each_s':5,'tor_on_s':4,'tor_off_s':2},cause=G)
edit(61,'비교 검토: 나눈다는 말의 근거를 더함. 인원이 고정값이 아니라고 범위에 적음',scope='16명과 14명은 큰 편성의 예다. TOR은 12명과 10명을 예로 든다',add=[ev(S+'phil','violins are grouped into Firsts and Seconds')] if 'violins are grouped into Firsts and Seconds' in TXT[S+'phil'] else [],cause=G)
edit(61,'상충으로 적은 TOR의 예를 근거 칸에도 둠',add=[ev(S+'tor_string-basics','A symphony orchestra might have 12 first violins, 10 second violins, 8 violas, 8 cellos, and 6 basses.','partial',note='다른 인원의 예')])
for x in C: x['tier']=V.tier_for(x['layer'],x['profile_field'],'v4')
d['sources']=[dict(source_id=sid(s),title=P[s]['title'],url=P[s]['url'],kind=P[s]['kind'],origin_group=P[s]['origin_group'],accessed=D,cache_stem=s,text_sha256=P[s]['text_sha256']) for s in sorted(used)]
NOTE={'triple_stop':'세게 켤 때만 잠깐 함께, 보통은 펼침','quadruple_stop':'보통 펼치거나 나눔. 네 음이 정확히 함께 울리는지는 보류','martele':'활현악기 전체를 말하는 자료로 확인','portamento':'활현악기 전체를 말하는 자료로 확인','left_hand_pizzicato':'주의해서 씀','artificial_harmonic':'완전4도 건드리기가 기본. 완전5도는 위험하다고 함'}
for r in d['capability_matrix']: r['instrument']='unknown' if by[r['instrument_claim']]['verdict']=='held' else 'yes'; r['note']=(NOTE.get(r['technique'],'')+'. ' if r['technique'] in NOTE else '')+'음원에 있는지는 technique_availability.json에 있다'
d['revision']=2; d['revision_history'].append(dict(revision=2,date=D,what='비교 검토 반영'))
RR='build/ike_p2a/reread.json'
import os
if os.path.exists(RR):
    a=json.load(open(RR)); a=a.get('answer',a)
    for i in sorted(changed):
        x=by[i]; v=a['claims'][i]['verdict']; h(x,'reviewed',x['verdict'],x['verdict'],f"재검토 판정 {v}({x['wording_rev']}판 문장)",'재검토 세션(새 세션)')
        if v=='agree': x['review'].update(state='reviewed',wording_rev=x['wording_rev'],verdict='agree',ref='docs/ike/violin/review.json#reread')
    d['revision']=3; d['revision_history'].append(dict(revision=3,date=D,what='새 세션의 재검토 반영'))
    if os.path.exists('build/ike_p2a/after_reread.py'): exec(open('build/ike_p2a/after_reread.py').read())
json.dump(d,open('docs/ike/violin/research.json','w'),ensure_ascii=False,indent=1)
json.dump(sorted(changed),open('build/ike_p2a/changed.json','w'))
print({v:sum(x['verdict']==v for x in C) for v in('approved','conditional','held')},'바뀐 주장',len(changed),sorted(i[-3:] for i in changed))
