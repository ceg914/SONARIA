"""재검토 결과를 적고 review.json, 수동 확인, 공통 후보, 배포 데이터를 만든다. 한 번만 돌린다."""
import json, subprocess, sys
from pathlib import Path
sys.path.insert(0, 'docs/ike/tools'); import ike_validate as V
P = Path('docs/ike/piano'); B = Path('build/ike_p2c2'); load = lambda p: json.loads(Path(p).read_text()); dump = lambda o, p: Path(p).write_text(json.dumps(o, ensure_ascii=False, indent=1))
u = lambda n: {k: v for k, v in load(B / f'{n}.usage.json').items() if k in ('new_tokens', 'output_tokens', 'seconds')}
cmp, rr = load(B / 'compare.json'), load(B / 'reread.json')['claims']
d = load(P / 'research.json'); by = {c['id']: c for c in d['claims']}
assert set(cmp['claims']) == {c['id'] for c in d['claims'] if c['verdict'] in ('approved', 'conditional')} and all(v['verdict'] == 'agree' for v in rr.values())
for i in rr:
    c = by[i]; c['review'].update(state='reviewed', wording_rev=c['wording_rev'], verdict='agree', ref='docs/ike/piano/review.json#second_review.reread')
    c['history'].append({'date': '2026-12-24', 'type': 'reviewed', 'from': 'approved', 'to': 'approved', 'reason': '고친 문장이나 근거의 2차 재검토 판정 agree', 'by': '2차 재검토 세션', 'criteria_version': 'v4', 'cause': 'none'})
dump(d, P / 'research.json')
bad = [k for k, v in cmp['claims'].items() if v['verdict'] != 'agree']; ratio = round(len(bad) / len(cmp['claims']), 3); assert ratio <= 0.3
r = load(P / 'review.json'); assert 'second_review' not in r
r['second_review'] = dict(date='2026-12-24', criteria='docs/ike/IKE_P2C_COMMON_REVIEW2_PLAN.md', decides_release=True,
    independence=dict(model='1차와 같은 Claude 모델', comparison='1차 판정, 비율, 상한, 재검토하는 까닭을 모르는 새 세션 하나가 공통 주장만 보았다', reread='바뀐 주장만 받은 새 세션 하나',
                      limit='같은 모델이라 같은 방향의 오류가 남을 수 있다. 1차에서 찾은 오류를 고친 문장을 다시 본 비율이라 1차 비율과 뜻이 똑같지 않다'),
    correction=dict(claims=len(cmp['claims']), changed_by_verdict=bad, ratio=ratio, limit=0.3, within_limit=ratio <= 0.3, reworded_after_review=bad, evidence_changed=['PNO-I-014'],
                    note='분모는 승인 주장 전부, 분자는 agree가 아닌 판정. 주석을 보고 근거만 고친 PNO-I-014는 분자에 넣지 않았다. 작곡 규칙은 다시 검토하지 않았다'),
    comparison=dict(prompt='docs/ike/prompts/compare_review_piano_common.txt', usage_all=u('compare'), **cmp),
    resolution=dict(claims={i: [h['reason'] for h in by[i]['history'] if h['by'] == '2차 검토 조정 세션' and h['type'] in ('restated', 'evidence_added')][-1:] for i in rr},
                    not_accepted={'PNO-I-008·026·027·028의 주석': '판정이 agree라 문장과 근거를 그대로 두었다. 근거를 더 붙이라는 제안은 여기 기록으로 남긴다', '가운데 페달': '악기마다 달라 그랜드·업라이트 데이터에 따로 있다'}),
    reread=dict(prompt='docs/ike/prompts/reread_piano_common.txt', usage_all=u('reread'), claims=rr))
dump(r, P / 'review.json')
old = {(x['code'], x['claim'], x['what']): x for x in load(P / 'manual_checks.json')['checks']}; out = []
for it in V.manual_items(d):
    c = by[it['claim']]; rv = it['claim'] in cmp['claims']
    out.append(dict(code=it['code'], claim=it['claim'], wording_rev=c['wording_rev'], what=it.get('what') or it.get('msg'), decision='ok',
        reason='2차 비교 검토가 문장을 근거와 견주어 판정했다. 고친 주장은 재검토를 거쳤다' if rv else '보류 주장이라 배포되지 않는다. 문장이 근거의 말을 옮긴 것인지만 확인했다', by='2차 비교 검토 세션(review.json)' if rv else '본 조사 세션'))
m = load(P / 'manual_checks.json'); m['checks'] = out; dump(m, P / 'manual_checks.json')
k = load('docs/ike/common/piano.json'); C = {x['id']: x for x in k['candidates']}
C['PIA-07'].update(status={'grand_piano': '조건부 적용', 'upright_piano': '조건부 적용'}, both_confirmed=False, statement='보통 음 하나에 줄이 하나에서 셋까지 있고 낮은 줄은 구리선을 감는다',
    exception_search='블뤼트너 알리쿼트의 넷째 줄은 해머가 치지 않는, 울림을 위해 더한 줄이고 한 제조사의 것이다. 2차 검토에서 이 예외가 주장에 없다고 나와 조건으로 적었다. 음역 숫자는 콘서트 그랜드의 값이라 공통으로 쓰지 않는다')
C['PIA-05']['exception_search'] = '맨 위쪽 음에는 댐퍼가 없을 수 있다. 페달로 댐퍼를 들어 두면 건반을 떼어도 멈추지 않는다'
C['PIA-11']['status']['upright_piano'] = '조건부 적용'; C['PIA-11']['both_confirmed'] = False; C['PIA-11']['exception_search'] += '. 그랜드와 비슷하게 작동하는 고급 업라이트가 조금 있다'
ok = [i for i, x in C.items() if set(x['status'].values()) == {'확인'}]
for i, x in C.items(): x['common'] = i in ok
k.update(status='partially_confirmed', confirmed_common=ok, waiting_for_decision=[], scope_of_common='현대 표준 어쿠스틱 그랜드와 업라이트. 다른 건반악기에는 적용하지 않는다',
    how_to_use='confirmed_common만 두 피아노의 공통 지식이다. 배포 데이터는 악기마다 그 악기의 주장에서만 만든다. 공통 주장의 비교 검토 수정 비율은 1차 38.1%(상한 30% 초과로 보류), 2차 14.3%다. 2차 결과로 확정했다')
dump(k, 'docs/ike/common/piano.json')
rel = P / 'piano_approved.json'
print(subprocess.run([sys.executable, 'docs/ike/tools/ike_release.py', str(P / 'research.json'), str(rel)], capture_output=True, text=True))
x = subprocess.run([sys.executable, 'docs/ike/tools/ike_validate.py', str(P / 'research.json'), '--text-dir', str(B / 'txt'), '--release', str(rel), '--rules', str(P / 'composition_rules.json'), '--json', str(P / 'validation_result.json')], capture_output=True, text=True)
print(x.stdout[-1500:], x.stderr[-500:]); print(bad, ratio, ok, len(out))
