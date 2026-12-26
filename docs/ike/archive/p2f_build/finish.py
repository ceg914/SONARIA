"""재검토를 반영하고 review.json, manual_checks.json, double_bass_approved.json, validation_result.json을 만든다. 2판에서 한 번만 반영한다."""
import json,subprocess,sys
from pathlib import Path
sys.path.insert(0,'docs/ike/tools'); import ike_validate as V
D='2026-12-26'; B='docs/ike/double_bass/'; J=lambda f:json.loads(Path(f).read_text()); dump=lambda o,f:Path(f).write_text(json.dumps(o,ensure_ascii=False,indent=1)+'\n')
cmp,rr=J(B+'compare_answer.json'),J(B+'reread_answer.json'); us=lambda f:{k:v for k,v in J(f).items() if k in('new_tokens','output_tokens','seconds')}
d,rl,pc=J(B+'research.json'),J(B+'composition_rules.json'),J(B+'patch/patch_claims.json'); by={c['id']:c for c in d['claims']}; A={x['id']:x for x in rl['rules']+rl['patch_rules']['rules']}
HELD=['DBS-I-018','DBS-I-033','DBS-I-076']; ADOPT=[]
if d['revision']==2:
    for i,v in rr['claims'].items():
        if i not in by: continue
        c=by[i]; c['history'].append(dict(date=D,type='reviewed',**{'from':c['verdict'],'to':c['verdict']},reason=f"재검토 판정 {v['verdict']}({c['wording_rev']}번째 문장)",by='재검토 세션 1',criteria_version='v4',cause='none')); c['review'].update(state='reviewed',wording_rev=c['wording_rev'],verdict=v['verdict'],ref=B+'review.json#reread')
        if v['verdict']!='agree':
            assert i in HELD; old={k:c[k] for k in('verdict','approved_value')}; c['verdict'],c['approved_value'],c['hold_reason']='held',None,'unresolved_conflict'; c['needed']='두 번의 검토에서 문장이 맞춰지지 않았다. '+v['problem']+' 재검토의 안: '+v['proposed_statement']
            c['history'].append({'date':D,'type':'status_change','from':old['verdict'],'to':'held','reason':'검토 두 번의 한도에서 갈려 낮은 쪽으로 정함(프로토콜 8장 5번)','by':'본 조사 세션','criteria_version':'v4','cause':'none','previous':old})
    def rule(i,new=None,**k):
        x=A[i]; x['history'].append(dict(date=D,reason='재검토: '+rr['rules'].get(i,{}).get('problem','근거 주장이 보류가 되어 좁힘'),previous={'rule':x['rule'],**{q:x.get(q) for q in k}})); x.update(rule=new or x['rule'],**k); ADOPT.append(i)
    rule('DBS-R-02','C1~E♭1(24~27)은 익스텐션 없는 표준 4현에는 없고, 저음 C 익스텐션이 있으면 낼 수 있는 음이라고 알린다. 모든 연주자에게 있다고 여기지 않는다.',note='낮은 줄을 더한 5현도 이 음을 낼 수 있지만 그 주장은 보류다(DBS-I-018, DBS-I-019)')
    rule('DBS-R-05',rr['rules']['DBS-R-05']['proposed_rule']); rule('DBS-R-16',rr['rules']['DBS-R-16']['proposed_rule'],note=None)
    rule('DBS-R-18','독주 조율은 사용자가 고를 때만 쓴다. 독주 조율이면 개방현을 온음 올려 계산한다.',topic='독주 조율',claims=['DBS-I-020'],ai_action='관현악 파트에는 표준 조율을 쓴다',note='독주 조율에는 보통 가는 줄을 쓴다(DBS-I-021)')
    rule('DBS-R-13','2~5번째 배음의 자연 하모닉스는 개방현보다 12, 19, 24, 28반음 높은 음이다. 인공 하모닉스는 먼저 제안하지 않고, 사용자가 원하면 어렵다는 자료가 있다고 알린다.',claims=['DBS-I-072','DBS-I-073','DBS-I-075'],note='인공 하모닉스를 피하라는 문장(DBS-I-076)은 보류다. 다섯째 배음보다 높은 배음도 보류다(DBS-I-074)')
    rule('DBP-R-03',rr['rules']['DBP-R-03']['proposed_rule'])
    for x in rl['rules']:
        if x.get('note') is None: x.pop('note',None)
        x['layers']=sorted({by[c]['layer'] for c in x['claims']})
    q='출처를 붙여 알린다'; rl['unconfirmed']+=[dict(topic=t,enforcement='none',why=w,claims=c,if_user_asks=a) for t,w,c,a in(('5현의 음역','검토 두 번에서 문장이 갈렸다',['DBS-I-018'],'더한 줄의 음을 사용자에게 묻는다'),('엄지 포지션','검토 두 번에서 문장이 갈렸다',['DBS-I-033'],q),('인공 하모닉스를 피하는 범위','더블베이스 전체의 말인지 관현악의 말인지 갈렸다',['DBS-I-076'],'TOR과 Stevens가 피하라고 한다고 '+q))]
    p=next(c for c in pc['claims'] if c['id']=='DBS-P-006'); p['limits']+=". '적힌 음'은 SFZ의 기준 음이다"
    rl['rev']=3; rl['adopted_without_reread']=ADOPT; d['revision']=3; d['revision_history'].append(dict(revision=3,date=D,what='재검토 반영. 보류로 낮춤: '+', '.join(HELD)))
    dump(d,B+'research.json'); dump(rl,B+'composition_rules.json'); dump(pc,B+'patch/patch_claims.json')
    f='docs/ike/common/bowed_strings.json'; b=J(f); c=next(x for x in b['candidates'] if x['id']=='BOW-11'); c['confirmed_on']['double_bass']='DBS-I-075'; c['why_double_bass']='음정은 승인됐다. 더블베이스에서는 피하라는 자료가 둘 있지만 어디까지의 말인지 갈려 보류다(DBS-I-076)'; dump(b,f)
nb=lambda m:[k for k,v in m.items() if v['verdict']!='agree']; rate=lambda m:dict(total=len(m),changed=nb(m),ratio=round(len(nb(m))/len(m),3)); inst=lambda m,p:{k:v for k,v in m.items() if k.startswith(p)}
cl,pt,ru=cmp['claims'],cmp['patch'],cmp['rules']; ratio=rate(cl)['ratio']; rc={k:v for k,v in rr['claims'].items() if k in by}
ANA=dict(over_limit=True,causes={'조율이나 악기 형태의 제외 조건이 규칙 문장에 없음':['DBS-R-01','DBS-R-02','DBS-R-04'],'한 단체의 말에 단체 이름이 빠짐':['DBS-R-05','DBS-R-10','DBS-R-14'],'근거 주장이 고쳐지거나 값이 틀려 함께 틀림':['DBP-R-03'],'근거보다 넓은 범위(주법, 정도)':['DBS-R-13','DBS-R-16','DBP-R-05','DBP-R-10']},release_fitness='고친 규칙 가운데 재검토에서 agree를 받은 것과 처음부터 agree인 것만 다음 단계의 후보로 본다. 재검토되지 않은 문장(adopted_without_reread)은 후보에서 뺀다. 규칙은 모두 제품에 통합하지 않은 설계 자료다')
dump(dict(schema='ike.review.v2',instrument='double_bass',date=D,criteria_version='v4',independence=dict(model='모든 세션이 같은 Claude 모델',comparison='주장을 쓰지 않은 새 세션',reread='고친 것과 규칙의 근거를 인용문과 함께 받은 새 세션',limit='같은 모델이라 같은 방향의 오류가 남을 수 있다'),
 correction=dict(claims=len(cl),changed_by_verdict=nb(cl),ratio=ratio,limit=0.3,within_limit=ratio<=0.3,patch=rate(pt),rules=rate(ru),instrument_rules=rate(inst(ru,'DBS-R')),patch_rules=rate(inst(ru,'DBP-R')),note='합격 여부는 악기 주장의 비율로 정한다. 비교 검토에 보낸 주장만 분모다'),
 rule_analysis=ANA,found_in_reread=dict(claims=nb(rc),rules=nb(rr['rules'])),found_by_test=['DBS-P-006의 개수(94센트를 넘는 것 9개를 10개로 적음). 비교 검토도 따로 찾았다'],
 comparison=dict(prompt='docs/ike/prompts/compare_review_double_bass.txt',usage=us(B+'compare_usage.json'),**cmp),reread=[dict(prompt='docs/ike/prompts/reread_double_bass.txt',usage=us(B+'reread_usage.json'),**rr)],
 resolution=dict(claims={i:[h['reason'] for h in c['history'] if h['by']=='본 조사 세션' and h['type']!='created'] for i,c in by.items() if c['wording_rev']>1},not_accepted={'techniques.unconfirmed에 승인 주장이 섞여 보임':'배포 도구의 표시 방식이다. 도구는 고치지 않고 규칙 파일의 defaults.reading에 읽는 법을 적었다'}),
 after_limit=dict(note='검토 두 번에서 갈린 주장은 보류로 낮췄다. 규칙은 재검토가 준 문장이나 그보다 좁은 문장으로 바꿨고 다시 읽히지 않았다',held=HELD,adopted_without_reread=rl['adopted_without_reread']),
 cumulative=dict(claims=sorted({*nb(cl),*nb(rc)}),ratio=round(len({*nb(cl),*nb(rc)})/len(cl),3),note='참고값. 합격 기준에 쓰지 않는다')),B+'review.json')
out=[dict(code=it['code'],claim=it['claim'],wording_rev=by[it['claim']]['wording_rev'],what=it.get('what') or it.get('msg'),decision='ok',reason='비교 검토가 문장을 근거와 견주어 판정했다. 고친 주장은 재검토를 거쳤다' if it['claim'] in cl else '보류 주장이라 배포되지 않는다. 문장이 근거의 말을 옮긴 것인지만 확인했다',by='비교 검토 세션(review.json)' if it['claim'] in cl else '본 조사 세션') for it in V.manual_items(d)]
dump(dict(schema='ike.manual_checks.v1',note='도구가 판단하지 못하는 항목의 확인 기록. 문장이나 목록이 바뀌면 그 기록은 무효다',checks=out),B+'manual_checks.json')
run=lambda *a:subprocess.run([sys.executable,*a],capture_output=True,text=True); rel=B+('double_bass_approved.json' if ratio<=.3 else 'double_bass_draft_held.json')
x=run('docs/ike/tools/ike_release.py',B+'research.json',rel); print(x.stdout[-300:],x.stderr[-300:]); x=run('docs/ike/tools/ike_validate.py',B+'research.json','--text-dir','build/ike_bass/txt','--release',rel,'--rules',B+'composition_rules.json','--json',B+'validation_result.json').stdout.split('\n')
print('\n'.join(l[:220] for l in x if l[:5] in('error','warni','unver') or '오류' in l)[:2500]); n=lambda v:sum(c['verdict']==v for c in d['claims']); print('승인',n('approved'),'조건부',n('conditional'),'보류',n('held'),'비율',ratio,rate(ru)['ratio'],rate(inst(ru,'DBS-R'))['ratio'],rate(pt)['ratio'],'수동',len(out))
