"""2차 비교 검토(전체를 처음부터)를 붙이고 초안을 확정한다. finish.py 다음에 한 번 돌린다."""
import json, subprocess, sys
from pathlib import Path
sys.path.insert(0,'docs/ike/tools'); import ike_profile as P
B='docs/ike/trombone_f/'; D='2026-12-26'; dump=lambda o,f: Path(f).write_text(json.dumps(o,ensure_ascii=False,indent=1)+'\n'); J=lambda f: json.loads(Path(f).read_text())
d,q,r,C=J(B+'research.json'),J(B+'profile_links.json'),J(B+'review.json'),J('build/trombone_f/review2.json'); assert 'comparison2' not in r
rel=[c['id'] for c in d['claims'] if c['verdict']!='held']; bad=[k for k in rel if C['claims'][k]['verdict']!='agree']; ratio=round(len(bad)/len(rel),3); assert ratio<=0.3 and not bad
for c in d['claims']:
    v=C['claims'][c['id']]['verdict']; assert v=='agree'
    c['history'].append({'date':D,'type':'reviewed','from':c['verdict'],'to':c['verdict'],'reason':f"2차 비교 검토 판정 {v}({c['wording_rev']}번째 문장)",'by':'2차 비교 검토 세션','criteria_version':'v4','cause':'none'}); c['review'].update(state='reviewed',wording_rev=c['wording_rev'],verdict=v,ref=B+'review.json#comparison2')
dump(d,B+'research.json')
rb=[k for k,v in C['rules'].items() if v['verdict']!='agree']
r['correction2']=dict(claims=len(rel),changed_by_verdict=bad,ratio=ratio,limit=0.3,within_limit=True,rules=dict(total=len(C['rules']),changed=rb,ratio=round(len(rb)/len(C['rules']),3)),note='사용자 승인으로 전체를 새 세션이 처음부터 다시 보았다. 돌리기 전에 분모(배포 주장 5개)와 상한을 정했다. 1차의 33.3%는 correction에 그대로 둔다')
r['comparison2']=dict(prompt='docs/ike/prompts/review_trombone_f.txt',usage={k:v for k,v in J('build/trombone_f/review2.usage.json').items() if k in('new_tokens','output_tokens','seconds')},**C)
r['after_limit'].update(adopted_without_reread=[],note='TBF-R-01의 문장은 2차 비교 검토가 agree로 보았다'); dump(r,B+'review.json')
Path(B+'trombone_f_draft_held.json').unlink(); OUT=B+'trombone_f_approved.json'; run=lambda *a: subprocess.run([sys.executable,*a],capture_output=True,text=True)
print(run('docs/ike/tools/ike_release.py',B+'research.json',OUT).stderr[-300:]); print(run('docs/ike/tools/ike_validate.py',B+'research.json','--text-dir','build/ike_brass2/txt','--release',OUT,'--rules',B+'composition_rules.json','--json',B+'validation_result.json').stdout[-300:])
q['instruments']['trombone_f']['own']='trombone_f/trombone_f_approved.json'; dump(q,B+'profile_links.json'); dump(P.build('trombone_f',links=q),B+'profile_linked.json')
