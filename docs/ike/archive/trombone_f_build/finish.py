"""재검토를 붙이고 review.json, manual_checks.json, 초안 데이터, 연결 데이터를 만든다. apply.py 다음에 한 번 돌린다."""
import json, subprocess, sys
from pathlib import Path
sys.path.insert(0,'docs/ike/tools'); import ike_validate as V
B='docs/ike/trombone_f/'; D='2026-12-26'; g=lambda n: json.loads(Path(f'build/trombone_f/{n}.json').read_text()); dump=lambda o,f: Path(f).write_text(json.dumps(o,ensure_ascii=False,indent=1)+'\n')
u=lambda n: {k:v for k,v in g(n+'.usage').items() if k in ('new_tokens','output_tokens','seconds')}
d=json.load(open(B+'research.json')); q=json.load(open(B+'composition_rules.json')); by={c['id']:c for c in d['claims']}; C,R=g('review'),g('reread')
H=lambda c,t,r,w: c['history'].append({'date':D,'type':t,'from':c['verdict'],'to':c['verdict'],'reason':r,'by':w,'criteria_version':'v4','cause':'none'})
for i,v in R['claims'].items():
    c=by[i]; H(c,'reviewed',f"재검토 판정 {v['verdict']}({c['wording_rev']}번째 문장)",'재검토 세션 1'); c['review'].update(state='reviewed',wording_rev=c['wording_rev'],verdict='cannot_verify' if v['verdict']=='hold' else v['verdict'],ref=B+'review.json#reread')
c=by['TBF-I-006']; c['statement']=R['claims']['TBF-I-006']['proposed_statement']; c['wording_rev']=2; H(c,'restated','재검토: 입술 트릴과의 비교는 인용문에 없어 뺐다. 보류는 그대로','본 조사 세션')
r=q['rules'][0]; r['history'].append(dict(date=D,reason='재검토: 숙련자라는 조건이 빠졌다. 준 문장을 그대로 옮김',previous={'rule':r['rule']})); r['rule']=R['rules']['TBF-R-01']['proposed_rule']
dump(d,B+'research.json'); dump(q,B+'composition_rules.json')
rel=[k for k in ('TBF-I-001','TBF-I-002','TBF-I-003','TBF-I-004','TBF-I-005','TBF-I-006')]; bad=[k for k in rel if C['claims'][k]['verdict']!='agree']; ratio=round(len(bad)/len(rel),3); rb=[k for k,v in C['rules'].items() if v['verdict']!='agree']
dump(dict(schema='ike.review.v2',instrument='trombone_f',date=D,criteria_version='v4',independence=dict(model='모든 세션이 같은 Claude 모델',blind='새 블라인드는 없다. 기본 테너의 블라인드 TB07(F 밸브)을 함께 쓴다',comparison='주장을 쓰지 않은 새 세션',limit='같은 모델이라 같은 방향의 오류가 남을 수 있다'),
 correction=dict(claims=len(rel),changed_by_verdict=bad,ratio=ratio,limit=0.3,within_limit=ratio<=0.3,rules=dict(total=len(C['rules']),changed=rb,ratio=round(len(rb)/len(C['rules']),3)),note='검토 때 배포하려던 주장 6개가 분모다. 상한을 넘어 초안으로 낸다. 분모가 작다는 까닭으로 기준을 바꾸지 않았다'),
 comparison=dict(prompt='docs/ike/prompts/review_trombone_f.txt',usage=u('review'),**C),after_limit=dict(held=['TBF-I-006'],removed_rules=['TBF-R-04'],adopted_without_reread=['TBF-R-01']),
 reread=[dict(prompt='docs/ike/prompts/reread_trombone_f.txt',usage=u('reread'),**R)]),B+'review.json')
dump(dict(schema='ike.manual_checks.v1',note='도구가 판단하지 못하는 항목의 확인 기록',checks=[dict(code=x['code'],claim=x['claim'],wording_rev=by[x['claim']]['wording_rev'],what=x.get('what') or x.get('msg'),decision='ok',reason='비교 검토나 재검토가 문장을 근거와 견주었다' if by[x['claim']]['verdict']!='held' else '보류라 배포되지 않는다',by='검토 세션(review.json)') for x in V.manual_items(d)]),B+'manual_checks.json')
run=lambda *a: subprocess.run([sys.executable,*a],capture_output=True,text=True); OUT=B+('trombone_f_approved.json' if ratio<=0.3 else 'trombone_f_draft_held.json')
print(run('docs/ike/tools/ike_release.py',B+'research.json',OUT).stderr[-300:]); print(run('docs/ike/tools/ike_validate.py',B+'research.json','--text-dir','build/ike_brass2/txt','--release',OUT,'--rules',B+'composition_rules.json','--json',B+'validation_result.json').stdout[-900:])
# 연결표: 기본 테너가 공통, F 밸브 테너가 own
T=lambda *n: [f'TBN-I-{x:03}' for x in n]; F=lambda *n: [f'TBF-I-{x:03}' for x in n]; NV='밸브를 쓰지 않을 때'
fields=dict(transposition=dict(common=T(1)),range=dict(own=F(4),common=T(3,5,6,12),overridden={'TBN-I-003':'TBF-I-004','TBN-I-006':'TBF-I-004'},note='F 밸브로 C2까지 이어진다(TBN-I-012). 위끝은 보류'),
 pedal=dict(common=T(7),note='F 밸브를 쓴 페달 톤은 보류(TBF-I-008)'),fundamental=dict(own=F(1),common=T(2),limits={'TBN-I-002':[NV]}),slide=dict(own=F(3,5),common=T(11),limits={'TBN-I-011':[NV]}),tube=dict(own=F(2),common=T(14,15),limits={'TBN-I-014':[NV]}),
 sound_source=dict(common=T(9,10)),breath_and_rest=dict(common=T(16,18)),articulation=dict(common=T(20,21,23)),trill=dict(common=T(24),note='밸브 트릴은 보류(TBF-I-006)'),glissando=dict(common=T(25,26),limits={'TBN-I-025':[NV]},note='밸브를 쓴 채로는 자리가 여섯이라 반음 5개까지다(TBF-R-03). 직접 말한 자료는 보류(TBF-I-007)'),
 other_techniques=dict(common=T(27,28,29,30)),mute=dict(common=T(32,33),note='왼손으로 약음기를 다룰 때의 밸브는 보류(TBF-I-009)'),section=dict(common=T(34)),family=dict(common=T(35)))
dump(dict(comment='기본 테너와 F 밸브 테너를 잇는 표. ike_profile.py의 build에 넘긴다. 악기의 말이 먼저다',version=1,fields=list(fields),patch_support='trombone_f/patch_support.json',instruments=dict(trombone_f=dict(fields=fields,common='trombone/trombone_approved.json',own=OUT[len('docs/ike/'):],common_rules='trombone/composition_rules.json',own_rules='trombone_f/composition_rules.json',rules_overridden={'TBN-R-02':'TBF-R-01','TBN-R-05':'TBF-R-03'},patches=[]))),B+'profile_links.json')
dump(dict(note='VSCO의 트롬본에 F 밸브가 있는지는 파일에 적혀 있지 않다. 37번과 39번의 기준 녹음이 있어 그럴 수 있지만 확인하지 못해 어느 종류에도 붙이지 않는다(TBN-P-003)',patches=[]),B+'patch_support.json')
import ike_profile as P  # noqa: E402
o=P.build('trombone_f',links=P.load('trombone_f/profile_links.json')); dump(o,B+'profile_linked.json'); print(len(o['instrument_facts']),'칸, 잇지 않음',o['not_linked'])
