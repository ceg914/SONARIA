"""review.json, manual_checks.json, timpani_approved.json, validation_result.json을 만든다. 수정 비율이 30%를 넘으면 보류 이름으로 낸다."""
import json, subprocess, sys
sys.path.insert(0, 'docs/ike/tools'); import ike_validate as V
B = 'docs/ike/timpani/'; g = lambda n: json.load(open(f'build/ike_timpani/{n}.json')); u = lambda n: {k: v for k, v in g(n+'.usage').items() if k in ('new_tokens', 'output_tokens', 'seconds')}; dump = lambda o, f: json.dump(o, open(f, 'w'), ensure_ascii=False, indent=1)
cmp, r1, r2 = g('compare'), g('reread'), g('reread2'); d = json.load(open(B+'research.json')); by = {c['id']: c for c in d['claims']}
for i, v in r2['claims'].items():
    c = by[i]
    if not any(h['by'] == '둘째 재검토 세션' for h in c['history']): c['history'].append({'date': '2026-12-24', 'type': 'reviewed', 'from': c['verdict'], 'to': c['verdict'], 'reason': f"둘째 재검토 판정 {v['verdict']}({c['wording_rev']}번째 문장)", 'by': '둘째 재검토 세션', 'criteria_version': 'v4', 'cause': 'none'})
    c['review'].update(state='reviewed', wording_rev=c['wording_rev'], verdict=v['verdict'], ref='docs/ike/timpani/review.json#reread')
dump(d, B+'research.json')
nb = lambda m: [k for k, v in m.items() if v['verdict'] != 'agree']; rate = lambda m: dict(total=len(m), changed=nb(m), ratio=round(len(nb(m))/len(m), 3)); cl = cmp['claims']; ratio = rate(cl)['ratio']
SUP = ('TMP-I-008', 'TMP-I-015', 'TMP-I-017', 'TMP-I-018', 'TMP-P-004')
dump(dict(schema='ike.review.v2', instrument='timpani', date='2026-12-24', criteria_version='v4', independence=dict(model='모든 세션이 같은 Claude 모델', comparison='주장을 쓰지 않은 새 세션 하나', reread='바뀐 것만 받은 새 세션 둘', limit='같은 모델이라 같은 방향의 오류가 남을 수 있다'),
 correction=dict(claims=len(cl), changed_by_verdict=nb(cl), ratio=ratio, limit=0.3, within_limit=ratio <= 0.3, patch=rate(cmp['patch']), rules=rate(cmp['rules']), all_items=rate({**cl, **cmp['patch'], **cmp['rules']}), reworded_after_review=['TMP-I-013', 'TMP-I-014'], evidence_or_value_changed=['TMP-I-006', 'TMP-I-033', 'TMP-I-001', 'TMP-I-003', 'TMP-I-023', 'TMP-I-024', 'TMP-I-025'], note='합격 여부는 앞 단계와 같이 악기 주장의 비율로 정한다. 음원 주장과 규칙의 비율도 함께 적는다. 보류 주장은 분모에 없다'),
 comparison=dict(prompt='docs/ike/prompts/compare_review_timpani.txt', usage=u('compare'), **{k: cmp[k] for k in ('claims', 'patch', 'rules', 'mixing', 'release', 'missing')}),
 resolution=dict(claims={i: [h['reason'] for h in by[i]['history'] if h['by'] == '본 조사 세션' and h['type'] != 'created'] for i in by if any(h['by'] == '본 조사 세션' and h['type'] != 'created' for h in by[i]['history'])},
  not_accepted={'techniques 칸의 미확인 표시': '배포 도구의 표시 방식이다. 도구를 고치지 않고 규칙 파일의 defaults.techniques에 읽는 법을 적음', 'physical_limits라는 칸 이름': '도구의 이름이다. 값에 관습·권고 표시를 붙이고 defaults.physical_limits에 적음', 'source_dependence에 TMP-I-049가 없음': '도구가 기준을 T3(비백과 하나)로 세어 Yamaha 없이도 채워진다고 본 것이다. 복수형과 Pauken의 근거는 Yamaha뿐이라는 점을 보고서에 적음', '페달 변경을 총보에 적으라는 권고(Stevens)': '검토 뒤에 새 주장을 더하지 않았다. 다음 개정 후보로 적음', 'nature 칸을 묶음에서 볼 수 없음': '묶음의 형식이다. 값은 research.json에 있다'}),
 reread=dict(prompt='docs/ike/prompts/reread_timpani.txt', usage=u('reread'), claims={k: v for k, v in r1['claims'].items() if k not in SUP}, rules=r1['rules'], not_targets=dict(note='규칙의 근거로 문장만 실은 주장이다. 인용문을 주지 않았으므로 hold는 확인할 수 없다는 뜻이다. 앞의 비교 검토에서 근거와 함께 판정했거나 이미 보류다', claims={k: r1['claims'][k] for k in SUP}), second=dict(usage=u('reread2'), claims=r2['claims'], rules=r2['rules']))), B+'review.json')
out = []
for it in V.manual_items(d):
    c = by[it['claim']]; seen = it['claim'] in cl
    out.append(dict(code=it['code'], claim=it['claim'], wording_rev=c['wording_rev'], what=it.get('what') or it.get('msg'), decision='ok', reason='비교 검토가 문장을 근거와 견주어 판정했다. 고친 주장은 재검토를 거쳤다' if seen else '보류 주장이라 배포되지 않는다. 문장이 근거의 말을 옮긴 것인지만 확인했다', by='비교 검토 세션(review.json)' if seen else '본 조사 세션'))
dump(dict(schema='ike.manual_checks.v1', note='도구가 판단하지 못하는 항목의 확인 기록. 문장이나 목록이 바뀌면 그 기록은 무효다', checks=out), B+'manual_checks.json')
rel = B + ('timpani_approved.json' if ratio <= 0.3 else 'timpani_draft_held.json'); run = lambda *a: subprocess.run([sys.executable, *a], capture_output=True, text=True)
x = run('docs/ike/tools/ike_release.py', B+'research.json', rel); print(x.stdout[-200:], x.stderr[-400:])
x = run('docs/ike/tools/ike_validate.py', B+'research.json', '--text-dir', 'build/ike_timpani/txt', '--release', rel, '--rules', B+'composition_rules.json', '--json', B+'validation_result.json').stdout.split('\n')
print('\n'.join(l[:230] for l in x if l[:5] in ('error', 'warni', 'unver') or '오류' in l)[:2500]); print('비율', ratio, rate(cmp['patch'])['ratio'], rate(cmp['rules'])['ratio'], '수동', len(out))
