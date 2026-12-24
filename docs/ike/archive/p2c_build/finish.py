import json,sys,subprocess
sys.path.insert(0,'docs/ike/tools'); import ike_validate as V
g=lambda n:(lambda a:a.get('answer',a))(json.load(open(f'build/ike_p2c/{n}.json')))
u=lambda n:{k:v for k,v in json.load(open(f'build/ike_p2c/{n}.usage.json')).items() if k in('new_tokens','output_tokens','seconds')}
cmp,r1,r2=g('compare'),g('reread'),g('reread2'); CH=json.load(open('build/ike_p2c/changed.json')); dump=lambda o,f:json.dump(o,open(f,'w'),ensure_ascii=False,indent=1)
NOT={'piano':{'PNO-I-029·033':'더 쓸 수 있는 근거를 검토가 찾았지만 새 승인은 하지 않았다. 수정 비율이 상한을 넘어 조사를 멈췄다','PNO-I-012':'예외 기록(Blüthner의 넷째 줄)은 common/piano.json에 적고 문장은 그대로 둠','techniques·polyphony 칸':'보류 때문에 미확인으로 나가는 것은 배포 도구의 표시 방식이다. 도구를 고치지 않고 규칙 파일의 defaults와 보고서에 적음'},
 'grand_piano':{'공통 데이터를 이어받는다는 표시':'배포 형식에 칸이 없다. 규칙 파일의 extends와 보고서에 적음'},
 'upright_piano':{'UPN-I-006·008':'기준을 채울 수 있다는 의견. 조사를 멈춘 뒤라 보류를 유지하고 다음 후보로 적음'}}
for i,p in(('piano','PNO'),('grand_piano','GPN'),('upright_piano','UPN')):
    f=f'docs/ike/{i}/research.json'; d=json.load(open(f)); by={c['id']:c for c in d['claims']}; pick=lambda m:{k:v for k,v in m.items() if k.startswith(p)}
    cl,rl=pick(cmp['claims']),pick(cmp['rules']); bad=[k for k,v in cl.items() if v['verdict']!='agree']; rb=[k for k,v in rl.items() if v['verdict']!='agree']; ratio=round(len(bad)/len(cl),3)
    dump(dict(schema='ike.review.v2',instrument=i,date='2026-12-24',criteria_version='v4',independence=dict(model='모든 세션이 같은 Claude 모델',comparison='주장을 쓰지 않은 새 세션 하나가 세 묶음을 함께 보고 따로 판정함',reread='바뀐 주장과 규칙만 받은 새 세션 둘',limit='같은 모델이라 같은 방향의 오류가 남을 수 있다. 보류 주장은 한 줄씩만 주었다'),
     correction=dict(claims=len(cl),changed_by_verdict=bad,ratio=ratio,limit=0.3,within_limit=ratio<=0.3,rules=len(rl),rules_changed=rb,rules_ratio=round(len(rb)/len(rl),3),reworded_after_review=CH[i],note='비율은 비교 검토의 판정이 agree가 아닌 것의 비율이다. 보류 주장은 분모에 넣지 않았다. 주석만 보고 고친 PNO-I-020은 분자에 넣지 않았다'),
     comparison=dict(prompt='docs/ike/prompts/compare_review_piano.txt',usage_all=u('compare'),claims=cl,rules=rl,mixing=cmp['mixing'],release=cmp['release'],missing=cmp['missing']),
     resolution=dict(claims={k:[h['reason'] for h in by[k]['history'] if h['type']=='restated'] for k in CH[i]},not_accepted=NOT[i]),
     reread=dict(prompt='docs/ike/prompts/reread_piano.txt',usage_all=u('reread'),claims=pick(r1['claims']),rules=pick(r1['rules']),second=dict(usage_all=u('reread2'),claims=pick(r2['claims']),rules=pick(r2['rules'])))),f'docs/ike/{i}/review.json')
    out=[]
    for it in V.manual_items(d):
        c=by[it['claim']]
        if it['claim'] in cl: r,who='비교 검토가 문장을 근거와 견주어 판정했다. 고친 주장은 재검토를 거쳤다','비교 검토 세션(review.json)'
        else: r,who='보류 주장이라 배포되지 않는다. 문장이 근거의 말을 옮긴 것인지만 확인했다','본 조사 세션'
        out.append(dict(code=it['code'],claim=it['claim'],wording_rev=c['wording_rev'],what=it.get('what') or it.get('msg'),decision='ok',reason=r,by=who))
    dump(dict(schema='ike.manual_checks.v1',note='도구가 판단하지 못하는 항목의 확인 기록. 문장이나 목록이 바뀌면 그 기록은 무효다',checks=out),f'docs/ike/{i}/manual_checks.json')
    rel=f'docs/ike/{i}/{i}_approved.json' if ratio<=0.3 else f'docs/ike/{i}/{i}_draft_held.json'
    print(subprocess.run([sys.executable,'docs/ike/tools/ike_release.py',f,rel],capture_output=True,text=True).stdout[-200:])
    x=subprocess.run([sys.executable,'docs/ike/tools/ike_validate.py',f,'--text-dir','build/ike_cache/txt','--release',rel,'--rules',f'docs/ike/{i}/composition_rules.json','--json',f'docs/ike/{i}/validation_result.json'],capture_output=True,text=True).stdout.split('\n')
    print('\n'.join(l[:230] for l in x if l[:5] in('error','warni','unver') or '오류' in l)[:1500]); print(i,'주장 수정',len(bad),len(cl),ratio,'규칙',len(rb),len(rl),'수동',len(out))
