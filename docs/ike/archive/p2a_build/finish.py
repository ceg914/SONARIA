import json,sys,hashlib,subprocess
from pathlib import Path
sys.path.insert(0,'docs/ike/tools'); import ike_validate as V
d=json.load(open('docs/ike/violin/research.json')); by={c['id']:c for c in d['claims']}
g=lambda n:(lambda a:a.get('answer',a))(json.load(open(f'build/ike_p2a/{n}.json'))); cmp,re_=g('cmp'),g('reread'); ch=json.load(open('build/ike_p2a/changed.json'))
u=lambda n:{k:v for k,v in json.load(open(f'build/ike_p2a/{n}.usage.json')).items() if k in('new_tokens','cache_read','output_tokens','last_context','seconds')}
fixed=[i for i,v in cmp['claims'].items() if v['verdict']!='agree']
res={i:' / '.join(h['reason'] for h in by[i]['history'] if h['type'] in('restated','evidence_added','status_change')) for i in by if len(by[i]['history'])>2}
MINE='본 조사 세션. 비교 검토 뒤에 더한 근거를 본문에서 확인'
json.dump(dict(schema='ike.review.v2',instrument='violin',date='2026-12-23',criteria_version='v4',independence=dict(model='모든 세션이 같은 Claude 모델',comparison='주장을 쓰지 않은 새 세션. 블라인드 답, 주장, 규칙, 예외 탐색 기록, 예상 배포 데이터를 함께 받음',reread='두 세션과 다른 새 세션. 바뀐 주장과 규칙, 음역 그림만 받음',limit='같은 모델이라 같은 방향의 오류가 남을 수 있다'),
 correction=dict(claims=len(cmp['claims']),changed_by_verdict=fixed,ratio=round(len(fixed)/len(cmp['claims']),3),limit=0.3,rules=len(cmp['rules']),rules_changed=[k for k,v in cmp['rules'].items() if v['verdict']!='agree'],reworded_after_review=ch,note='비율은 비교 검토의 판정이 agree가 아닌 주장의 비율이다. agree의 메모를 받아 더 고친 주장은 reworded_after_review에 있다'),
 comparison=dict(prompt='docs/ike/prompts/compare_review_violin.txt',usage=u('cmp'),**cmp),resolution=dict(claims=res,rules='판정이 agree가 아닌 규칙은 모두 제안대로 고쳤다. VLN-R-09에는 여섯째 배음의 출처를 메모로 더했다',not_accepted={'VLN-I-006':'보류하지 않음. 검토 세션에 그림이 전달되지 않은 것이 이유였다. 재검토 세션이 그림을 직접 읽어 G3~G7을 확인했다'},release='조건부 주장이 섞인 필드는 usable_with_conditions로 나가게 도구를 고침(4판만). 연주법이 제한인 이유를 고쳐 적음. 연주법의 조건은 capability_matrix의 note에 적음'),
 reread=dict(prompt='docs/ike/prompts/reread_violin.txt',usage=u('reread'),**re_)),open('docs/ike/violin/review.json','w'),ensure_ascii=False,indent=1)
say={}
for who,m in(('비교 검토 세션(violin/review.json)',cmp['manual']),('재검토 세션(violin/review.json)',re_['manual'])):
    for x in m: say[x['claim'],x['code']]=(x,who)
late={i for i in by if any(h['type']=='evidence_added' for h in by[i]['history'])}-set(ch)|{'VLN-I-061'}
out=[];miss=[]
for it in V.manual_items(d):
    x=say.get((it['claim'],it['code']))
    if x and x[0]['ok']: r,who=x[0]['reason'],x[1]+('. 더한 근거는 '+MINE if it['claim'] in late else '')
    else: miss.append(it); continue
    out.append(dict(code=it['code'],claim=it['claim'],wording_rev=by[it['claim']]['wording_rev'],what=it.get('what') or it.get('msg'),decision='ok',reason=r,by=who))
json.dump(dict(schema='ike.manual_checks.v1',note='도구가 판단하지 못하는 항목의 확인 기록. 문장이나 목록이 바뀌면 그 기록은 무효다',checks=out),open('docs/ike/violin/manual_checks.json','w'),ensure_ascii=False,indent=1)
print('수동',len(out),'빠짐',miss[:6])
T={'vibrato':('부분','지속음에 이미 녹음돼 있음(30개 녹음 중 17개에서 확인). 끄거나 깊이를 바꿀 수 없음'),'pizzicato':('됨, 결함 있음','키스위치 39. 95·96번과 여린 77번이 무작위로 빠짐'),'spiccato':('됨','키스위치 38. 녹음 두 가지를 번갈아 씀'),'bowed_tremolo':('됨, 주의','키스위치 37. 59~65번이 30~33센트 낮음')}
rows=[]
for r in d['capability_matrix']:
    p,n=T.get(r['technique'],('미확인','이 이름의 녹음을 파일에서 찾지 못함. 다른 녹음을 짧게 치거나 겹쳐 흉내 내는 것은 재지 않음'))
    if r['technique'] in('triple_stop','quadruple_stop'): p,n='소리는 남','동시에 치면 여러 음이 난다(지속음과 트레몰로에서 잼). 한 연주자의 화음 연주를 녹음한 것이 아님'
    if r['technique']=='legato': p,n='미확인','음과 음을 잇는 녹음이나 설정을 찾지 못함'
    rows.append(dict(technique=r['technique'],label=r['label'],real_violin={'yes':'됨','unknown':'보류'}[r['instrument']],claim=r['instrument_claim'],condition=r['note'].split('음원에')[0].strip(' .'),patch=p,patch_note=n))
rows.insert(0,dict(technique='sustain',label='길게 켜기',real_violin='됨',claim='VLN-I-011',condition='한 활의 길이에 달림',patch='됨',patch_note='키스위치 36. 녹음이 끝나면 멈춤(잰 건반에서 11.6~16.2초)'))
rows.append(dict(technique='double_stop',label='두 음 겹음',real_violin='됨',claim='VLN-I-011',condition='서로 다른 줄, 한 손 자리',patch='소리는 남',patch_note='같은 녹음 두 개를 겹친 소리. 자연스러운지는 청취 전'))
json.dump(dict(schema='ike.technique_availability.v1',patch='vsco2ce.violin_ks',measured_in=['docs/ike/violin/patch_results_ks.json','docs/ike/violin/vibrato.json','docs/ike/violin/variant_gap_ks.json'],note='실제 악기로 되는 것과 이 음원으로 되는 것은 다른 칸이다. 한쪽을 다른 쪽의 근거로 쓰지 않는다. 청취는 미실시',rows=rows),open('docs/ike/violin/technique_availability.json','w'),ensure_ascii=False,indent=1)
