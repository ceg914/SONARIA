"""3차 검토 기록, 수동 확인, 공통 후보, 배포 데이터, 연결 데이터를 만든다. 한 번만 돌린다."""
import json, subprocess, sys
from pathlib import Path
sys.path.insert(0, 'docs/ike/tools'); import ike_validate as V
P = Path('docs/ike/piano'); B = Path('build/ike_p2c'); load = lambda p: json.loads(Path(p).read_text()); dump = lambda o, p: Path(p).write_text(json.dumps(o, ensure_ascii=False, indent=1))
u = lambda n: {k: v for k, v in load(B / f'{n}.usage.json').items() if k in ('new_tokens', 'output_tokens', 'seconds')}
raw, r1, r2 = load(B / 'c1.json'), load(B / 'c1re.json')['claims'], load(B / 'c1re2.json')['claims']
d = load(P / 'research.json'); by = {c['id']: c for c in d['claims']}
assert set(raw['claims']) == {c['id'] for c in d['claims'] if c['verdict'] != 'held'} and set(raw['held']) == {c['id'] for c in d['claims'] if c['verdict'] == 'held'} and r2['PNO-I-008']['verdict'] == 'agree'
c = by['PNO-I-008']; c['review'].update(state='reviewed', wording_rev=c['wording_rev'], verdict='agree', ref='docs/ike/piano/review.json#third_review.reread')
c['history'].append({'date': '2026-12-24', 'type': 'reviewed', 'from': 'approved', 'to': 'approved', 'reason': '근거를 채운 뒤의 재검토 판정 agree', 'by': '3차 둘째 재검토 세션', 'criteria_version': 'v4', 'cause': 'none'}); dump(d, P / 'research.json')
bad = [k for k, v in raw['claims'].items() if v['verdict'] != 'agree']; late = [k for k, v in r1.items() if v['verdict'] != 'agree' and k in raw['claims']]; n = len(raw['claims'])
r = load(P / 'review.json'); assert 'third_review' not in r
r['third_review'] = dict(date='2026-12-24', stage='P2-C.1', criteria='docs/ike/IKE_P2C1_PLAN.md', decides_release=True, reviewed_revision=3, released_revision=4,
    independence=dict(model='앞선 검토와 같은 Claude 모델', comparison='앞선 판정, 비율, 상한을 모르는 새 세션 하나', reread='바뀐 것만 받은 새 세션 둘', limit='같은 모델이라 같은 방향의 오류가 남을 수 있다. 두 번 고친 문장을 다시 본 비율이라 1차 비율과 뜻이 똑같지 않다'),
    correction=dict(claims=n, changed_by_verdict=bad, ratio=round(len(bad) / n, 3), limit=0.3, within_limit=len(bad) / n <= 0.3, reworded_after_review=[], evidence_changed=['PNO-I-008'],
        counting_reread=dict(claims=sorted(set(bad + late)), ratio=round(len(set(bad + late)) / n, 3)), note='ratio는 비교 검토의 판정만 센다. counting_reread는 재검토에서 근거가 모자란다고 나온 것까지 센 엄한 값이다. 둘 다 상한 아래다'),
    comparison=dict(prompt='docs/ike/prompts/review_piano_c1.txt', usage_all=u('c1'), **raw),
    resolution=dict(applied={'PNO-I-008': '적지 않은 상충 하나를 적고, 재검토가 찾은 빈 근거에 인용 셋을 더함. 문장은 그대로', 'PNO-I-005·PNO-I-033': '보류 근거에 빠진 말을 하나씩 더함. 판정은 보류 그대로', 'voices.cello': '한 연주자가 활로 켜는 경우라는 조건을 적음', 'voices.grand_piano·upright_piano': '따로 읽을 때 공통 상태를 먼저 읽으라고 안내를 바꿈'},
        not_applied={'PNO-I-029': '검토는 승인할 수 있다고 보았다. 새 승인은 이번 범위가 아니라 다음 개정 후보로 적었다', 'PNO-I-014·025의 주석': '판정이 agree라 데이터는 그대로 두고 여기 기록으로 남긴다'}),
    reread=dict(prompt='docs/ike/prompts/reread_piano_common.txt', usage_all=u('c1re'), claims=r1, second=dict(usage_all=u('c1re2'), claims=r2)))
dump(r, P / 'review.json')
out = []
for it in V.manual_items(d):
    c = by[it['claim']]; rv = it['claim'] in raw['claims']
    out.append(dict(code=it['code'], claim=it['claim'], wording_rev=c['wording_rev'], what=it.get('what') or it.get('msg'), decision='ok', by='3차 비교 검토 세션(review.json)',
        reason='3차 비교 검토가 문장을 근거와 견주어 판정했다' if rv else '보류 주장이라 배포되지 않는다. 3차 비교 검토가 보류 판정과 근거를 보았다'))
m = load(P / 'manual_checks.json'); m['checks'] = out; dump(m, P / 'manual_checks.json')
k = load('docs/ike/common/piano.json'); k['how_to_use'] += '. 3차(P2-C.1) 비교 검토는 0%, 재검토에서 찾은 근거 빠짐까지 세면 4.8%다. 악기별 값과의 연결은 schema/ike_profile_links.json과 각 악기의 profile_linked.json에 있다'; dump(k, 'docs/ike/common/piano.json')
L = load('docs/ike/schema/ike_profile_links.json')
if 'size' not in L['fields']:
    L['fields'] += ['size', 'type_character']
    for i, a, b in (('grand_piano', 'GPN-I-013', 'GPN-I-011'), ('upright_piano', 'UPN-I-012', 'UPN-I-014')): L['instruments'][i]['fields'].update(size={'own': [a]}, type_character={'own': [b]})
    L['instruments']['upright_piano']['fields']['middle_pedal']['note'] = '대부분 머플러이고 소스테누토는 드물다. 음원에서 가운데 페달 신호가 되는 것과 다른 이야기다'
dump(L, 'docs/ike/schema/ike_profile_links.json')
run = lambda *a: subprocess.run([sys.executable, *a], capture_output=True, text=True)
for i, s, o in [('flute', 'claims', 'flute_release'), ('clarinet', 'research', 'clarinet_approved')] + [(x, 'research', f'{x}_approved') for x in ('harp', 'violin', 'viola', 'cello', 'piano', 'grand_piano', 'upright_piano')]:
    x = run('docs/ike/tools/ike_release.py', f'docs/ike/{i}/{s}.json', f'docs/ike/{i}/{o}.json'); assert not x.returncode, x.stderr
for i in ('grand_piano', 'upright_piano'): print(run('docs/ike/tools/ike_profile.py', i, f'docs/ike/{i}/profile_linked.json').stdout[-60:])
for i in ('piano', 'grand_piano', 'upright_piano'):
    x = run('docs/ike/tools/ike_validate.py', f'docs/ike/{i}/research.json', '--text-dir', 'build/ike_p2c/txt', '--release', f'docs/ike/{i}/{i}_approved.json', '--rules', f'docs/ike/{i}/composition_rules.json', '--json', f'docs/ike/{i}/validation_result.json'); print(i, x.stdout[-300:], x.stderr[-300:])
