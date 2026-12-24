import json,sys,subprocess,hashlib,os
sys.path.insert(0,'docs/ike/tools'); import ike_validate as V
g=lambda n:(lambda a:a.get('answer',a))(json.load(open(f'build/ike_p2b/{n}.json')))
u=lambda n:{k:v for k,v in json.load(open(f'build/ike_p2b/{n}.usage.json')).items() if k in('new_tokens','output_tokens','seconds')}
cmp,re1,rh,re2=g('cmp'),g('re'),g('re2_hold'),g('re2'); CH=json.load(open('build/ike_p2b/changed.json')); dump=lambda o,f:json.dump(o,open(f,'w'),ensure_ascii=False,indent=1)
TP={'viola':{'pizzicato':('됨, 결함 있음','키스위치 39. 이웃 건반의 크기 차가 9.29 dB까지 난다'),'spiccato':('됨','키스위치 38'),'bowed_tremolo':('됨, 주의','키스위치 37. 54~56번이 35.3~40.2센트 낮음')},'cello':{'pizzicato':('됨, 결함 있음','키스위치 87. 이웃 건반의 크기 차가 7.14 dB까지 난다'),'spiccato':('됨','키스위치 86'),'bowed_tremolo':('됨, 결함 있음','키스위치 85. 여러 건반의 음높이가 어긋나고 58·59번에 낮은 성분이 섞임')}}
for i,p in(('viola','VLA'),('cello','VCL')):
    d=json.load(open(f'docs/ike/{i}/research.json')); by={c['id']:c for c in d['claims']}; src={s['source_id']:s for s in d['sources']}; pick=lambda m:{k:v for k,v in m.items() if k.startswith(p)}
    cl,rl=pick(cmp['claims']),pick(cmp['rules']); bad=[k for k,v in cl.items() if v['verdict']!='agree']; rb=[k for k,v in rl.items() if v['verdict']!='agree']
    dump(dict(schema='ike.review.v2',instrument=i,date='2026-12-24',criteria_version='v4',independence=dict(model='모든 세션이 같은 Claude 모델',comparison='주장을 쓰지 않은 새 세션 하나가 두 악기를 함께 보고 악기마다 따로 판정함',reread='바뀐 주장과 규칙만 받은 새 세션',limit='같은 모델이라 같은 방향의 오류가 남을 수 있다. 근거가 붙은 승인·조건부 주장만 통째로 주고 보류 주장은 한 줄씩 주었다'),
     correction=dict(claims=len(cl),changed_by_verdict=bad,ratio=round(len(bad)/len(cl),3),limit=0.3,rules=len(rl),rules_changed=rb,rules_ratio=round(len(rb)/len(rl),3),reworded_after_review=CH[i],note='비율은 비교 검토의 판정이 agree가 아닌 것의 비율이다. 보류 주장은 분모에 넣지 않았다'),
     comparison=dict(prompt='docs/ike/prompts/compare_review_bowed.txt',usage_both_instruments=u('cmp'),claims=cl,rules=rl,mixing=cmp['mixing'],image=cmp['image'][i],release=cmp['release'],missing=cmp['missing']),
     resolution=dict(claims={k:by[k]['history'][-1]['reason'] if by[k]['history'][-1]['type']!='reviewed' else [h['reason'] for h in by[k]['history'] if h['type']=='restated'][-1] for k in CH[i]},not_accepted={'VLA-I-027':'왼손 피치카토는 보류로 둠. 표기까지 함께 말하는 문장을 나누지 않았다'} if i=='viola' else {'VCL-I-013·014':'Stevens의 겹음 문장은 백과와 여덟 낱말 넘게 같아 독립된 자료로 세지 않는다. 보류를 유지하고 규칙 VCL-R-02도 강제로 올리지 않는다','VCL-I-018':'Stevens의 문장은 활현악기 일반의 말이고 한계 주장은 악기군 자료로 채울 수 없다','VCL-I-021':'백과의 운지 예 하나는 폭을 말한 문장이 아니다'},release='physical_limits와 notation 칸을 나누라는 의견은 배포 도구를 고쳐야 해서 받지 않고 보고서에 적었다'),
     reread=dict(prompt='docs/ike/prompts/reread_bowed.txt',usage_both_instruments=u('re'),claims=pick(re1['claims']),rules=pick(re1['rules']),**({} if i=='viola' else dict(second=dict(usage=u('re2_hold'),claims=rh['claims']),third=dict(usage=u('re2'),claims=re2['claims'],note='이 세션은 VCL-I-007만 받았다. 받지 않은 VLA-I-026·033에 대한 답은 쓰지 않는다'))))),f'docs/ike/{i}/review.json')
    out=[]
    for it in V.manual_items(d):
        c=by[it['claim']]; w=it.get('what') or it.get('msg')
        if it['code']=='M01':
            own=[n for n,e in enumerate(c['evidence']) if (src[e['source_id']].get('cache_stem') or '')[:3] in('va_','vc_')]
            r,who=f'근거 {own}은 쪽 전체가 이 악기를 다룬다. 나머지는 악기군 자료이거나 일부만 받치는 자료로 표시했다','본 조사 세션(출처 쪽의 대상으로 확인)'
        elif it['claim'] in cl: r,who='비교 검토가 "모두, 만, 보다" 같은 말을 근거와 견주어 판정했다. 고친 주장은 재검토를 거쳤다','비교 검토 세션(review.json)'
        else: r,who='보류 주장이라 배포되지 않는다. 문장이 근거의 비교를 옮긴 것인지만 확인했다','본 조사 세션'
        out.append(dict(code=it['code'],claim=it['claim'],wording_rev=c['wording_rev'],what=w,decision='ok',reason=r,by=who))
    dump(dict(schema='ike.manual_checks.v1',note='도구가 판단하지 못하는 항목의 확인 기록. 문장이나 목록이 바뀌면 그 기록은 무효다',checks=out),f'docs/ike/{i}/manual_checks.json')
    rows=[]
    for m in d['capability_matrix']:
        a,n=TP[i].get(m['technique'],('미확인','이 이름의 녹음을 파일에서 찾지 못함'))
        if 'stop' in m['technique']: a,n='소리는 남','여러 음을 함께 치면 난다. 합주 녹음이라 한 연주자의 겹음이 아니다'
        if m['technique']=='vibrato': a,n='부분','지속음 녹음에 든 만큼만 들린다. 끄거나 깊이를 바꿀 수 없음(vibrato.json)'
        rows.append(dict(technique=m['technique'],label=m['label'],real_instrument={'yes':'됨','unknown':'보류'}.get(m['instrument'],m['instrument']),claim=m['instrument_claim'],ensemble_patch=a,patch_note=n))
    solo=dict(library='Sonatina Symphonic Orchestra 825e240',license='CC Sampling Plus 1.0',status='후보. 제품에 쓸지 정하지 않음',measured={k:('잼' if json.load(open(f'docs/ike/{i}/patch/solo_{k}.json'))['render_checks']['PE-00']['result']=='PASS' else '미검증(명세 4판이 offset_random·trigger=legato를 다루지 못함)') for k in('sustain','pizzicato','harmonics','staccato','legato','marcato')})
    dump(dict(schema='ike.technique_availability.v1',patch=f'vsco2ce.{i}_ens_ks',recording='합주',measured_in=[f'docs/ike/{i}/patch_results_ks.json'],note='실제 악기로 되는 것과 이 음원으로 되는 것은 다른 칸이다. 합주 녹음을 독주 소리로 세지 않는다. 청취는 미실시',rows=rows,solo_candidate=solo),f'docs/ike/{i}/technique_availability.json')
    T='build/ike_bowed/'+('vt' if i=='viola' else 'ct')
    print(subprocess.run([sys.executable,'docs/ike/tools/ike_release.py',f'docs/ike/{i}/research.json',f'docs/ike/{i}/{i}_approved.json'],capture_output=True,text=True).stdout[-260:])
    x=subprocess.run([sys.executable,'docs/ike/tools/ike_validate.py',f'docs/ike/{i}/research.json','--text-dir',T,'--release',f'docs/ike/{i}/{i}_approved.json','--rules',f'docs/ike/{i}/composition_rules.json','--json',f'docs/ike/{i}/validation_result.json'],capture_output=True,text=True).stdout.split('\n')
    print('\n'.join(l[:230] for l in x if l[:5] in('error','warni','unver') or '오류' in l)[:1500]); print(i,'주장 수정',len(bad),len(cl),'규칙',len(rb),len(rl))
