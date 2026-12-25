"""비교 검토를 반영한다(research 2판, 규칙, 음원 주장). 바뀐 것과 그 근거만 담은 재검토 묶음을 만든다. 1판에서 한 번만 돌린다."""
import json, sys
from pathlib import Path
sys.path.insert(0, 'docs/ike/tools'); sys.path.insert(0, 'docs/ike/archive/p2e1_build'); import ike_packet; import lib
D, ME = '2026-12-25', '본 조사 세션'; raw = json.loads(Path('build/ike_brass/compare.json').read_text()); a = raw['claims']; OUT = Path('build/ike_sessions/p2e1_re_in'); OUT.mkdir(parents=True, exist_ok=True)
DATA = {}
for inst in ('trumpet', 'horn'):
    B = Path(f'docs/ike/{inst}'); d, rl, pc = (json.loads((B/f).read_text()) for f in ('research.json', 'composition_rules.json', 'patch/patch_claims.json')); assert d['revision'] == 1
    r = lib.R(inst); r.C = d['claims']; by = {c['id']: c for c in d['claims']}; DATA[inst] = dict(B=B, d=d, rl=rl, pc=pc, r=r, by=by, touched=set(), rules=[], patch=[])
    for i, v in a.items():
        if i in by: by[i]['history'].append(dict(date=D, type='reviewed', **{'from': by[i]['verdict'], 'to': by[i]['verdict']}, reason=f"비교 검토 판정 {v['verdict']}(1번째 문장)", by='비교 검토 세션', criteria_version='v4', cause='none')); by[i]['review'].update(state='reviewed', wording_rev=by[i]['wording_rev'], verdict=v['verdict'], ref=f'docs/ike/{inst}/review.json#comparison')
W = lambda i: DATA['trumpet' if i[0] == 'T' else 'horn']
def hist(c, typ, reason, prev=None, frm=None, **k): c['history'].append({'date': D, 'type': typ, 'from': frm or c['verdict'], 'to': c['verdict'], 'reason': reason, 'by': ME, 'criteria_version': 'v4', 'cause': 'none', **k, **({'previous': prev} if prev else {})})
def restate(i, reason, st=None, scope=None, value=None, add=(), cond=None, conf=(), verdict=None):
    w = W(i); c = w['by'][i]; old = {k: c[k] for k in ('statement', 'scope', 'approved_value', 'conditions')}; frm = c['verdict']
    c['statement'] = st or a[i]['proposed_statement']; c['wording_rev'] += 1
    if scope: c['scope'] = scope
    if value is not None: c['approved_value'] = value
    if cond is not None: c['conditions'] = cond
    if verdict: c['verdict'] = verdict
    c['evidence'] += list(add); c['conflicts'] += [dict(zip(('value', 'source', 'reason', 'resolved'), x)) for x in conf]; c['review'].update(state='unreviewed'); w['touched'].add(i); hist(c, 'restated', '비교 검토: '+reason, old, frm, previous_statement=old['statement'])
def touch(i, reason, add=(), cond=(), notes=None):
    w = W(i); c = w['by'][i]; old = dict(conditions=list(c['conditions']), evidence=len(c['evidence'])); c['evidence'] += list(add); c['conditions'] = c['conditions'] + list(cond)
    if notes: c['notes'] = notes
    w['touched'].add(i); hist(c, 'evidence_added' if add else 'reviewed', '비교 검토: '+reason+'. 문장은 그대로', old)
T, H = DATA['trumpet']['r'].ev, DATA['horn']['r'].ev
restate('TRP-I-017', '금관 전체를 비금관과 견준 말을 트럼펫의 말처럼 적었다')
restate('TRP-I-026', '미국의 고전 금관 주자 이야기를 고전 음악 전체로 넓혔다', value='가능. 미국 고전 주자는 아껴 쓴다고 함')
restate('TRP-I-029', '배음이 한 옥타브 높다는 말을 음역이나 이조의 말로 읽을 수 있다', value='배음이 한 옥타브 위. 음역이 한 옥타브 위라는 뜻이 아님', add=[T('hug_trumpet_range', 'There is normally no difference in range between a Bb trumpet and a piccolo trumpet', 'partial')])
restate('TRP-I-030', "원문은 '일반적으로'이다. 네 대를 상한처럼 적었다", add=[T('hug_section_brass', 'there are numerous variations on this, including massively expanded groupings where required', 'partial')])
restate('HRN-I-003', '페달 톤의 경계를 한 자료의 값으로 단정했다', cond=W('H')['by']['HRN-I-003']['conditions'] + ['값 35는 두 경계 가운데 높은 쪽이다. 34(나는 음 B♭1)까지 보통 음역으로 세는 자료가 둘 있다'], add=[H('hug_horn_range', "The notes below written F (C2-E2) are 'pedals' and should be handled with extreme caution!", 'yes', pc='적는 음')], conf=[('적는 음 F2 아래가 페달 톤', 'Philharmonia(Hugill)', 'TOR는 F2부터 페달 톤으로 센다. 두 경계를 문장에 함께 적었다', True)])
restate('HRN-I-013', 'Stevens는 적는 음 F3부터를 밝다고 한다. 겹치는 구간의 상충이 빠졌다', cond=['Stevens는 적는 음 F2~C3을 어둡고 흐리다, C3~F3을 깊고 단단하다, F3~C5를 밝고 영웅적이라고 나눈다'], add=[H('st_10', 'Bright and Heroic (F2-C4)', 'partial', 'table_value', pc='적는 음, C3=가운데 도')], conf=[('적는 음 F3~B3이 밝고 영웅적', 'Stevens', 'TOR는 같은 구간을 어둡다고 한다. 어느 쪽인지 정하지 않고 둘을 적었다', True)])
restate('HRN-I-014', "'중심 음역'의 뜻이 보류 주장에만 있었다. 경계를 문장에 적었다", st='적는 음 C5(나는 음 F4) 위는 밝고 화려하며 영웅적인 소리가 난다. TOR는 여리게 불기가 더 어렵다고 한다.', add=[H('tor_horn_family', 'is around the octave written from C4 to C5, sounding F3 to F4', 'partial', pc='적는 음')], cond=['경계는 자료마다 다르다. C5는 TOR의 경계이고 Stevens는 C5 아래도 밝고 영웅적이라고 한다', '여리게 불기 어렵다는 말은 TOR 한 단체의 것이다'])
restate('HRN-I-020', '빠른 악구가 호른에 맞지 않는다는 TOR의 말이 빠졌다', value='가능. 빠른 악구는 잘 맞지 않음', add=[H('tor_horn_family', 'Rapid passagework is not idiomatic to the horn, and fast music, even when played perfectly, lacks the brilliance and clarity it would have on the trumpet.', 'partial')])
restate('HRN-I-023', '입술 트릴이 되는 음역을 원문보다 좁게 적었다', add=[H('hug_horn_effects', 'Lip trills between two harmonics work well in the upper and middle registers.')])
restate('HRN-I-028', 'F관의 반음을 B♭관까지 넓혔다', scope=a['HRN-I-028']['proposed_scope'], verdict='conditional', cond=['B♭관에서 온음의 2/3쯤 올라간다는 말은 Yamaha 한 단체의 것이다. TOR와 Stevens는 관을 나누지 않고 반음이라고 한다'], add=[H('yam_ho_play002', 'When blowing normally, hand-stopping will raise the pitch of the F tube by a semi-tone, and the B♭tube by a two-thirds tone.')], conf=[('B♭관은 온음의 2/3쯤 올라감', 'Yamaha', '값 1은 F관으로 범위를 좁혔다', True)])
touch('TRP-I-001', '배포되는 값에 B♭ 트럼펫만이라는 조건이 없었다', cond=['B♭ 트럼펫의 값이다. C 트럼펫은 적는 대로 난다'])
touch('TRP-I-002', '배포되는 값에 페달 톤과 조율관의 예외가 없었다', cond=['페달 톤과 조율관을 늘여 내는 음은 넣지 않은 값이다'])
touch('TRP-I-013', '높을수록 커진다고 직접 말하는 문장을 더했다', add=[T('tor_trumpet', 'Although the loudness of the instrument definitely increases the higher it gets')])
touch('HRN-I-002', '배포되는 값에 옛 악보만이라는 조건이 없었다', cond=['옛 악보의 낮은음자리표에만 쓴다. 현대 악보의 낮은음자리표에는 쓰지 않는다'])
touch('HRN-I-030', 'Yamaha의 예는 F 호른이다', cond=['내려가는 폭은 관을 나누지 않은 말이거나 F 호른의 예다. B♭관의 폭은 확인하지 못했다'])
touch('HRN-I-031', '크기를 줄인다고 직접 말하는 문장을 더했다', add=[H('st_10', 'this not only subdues the volume ant ANY dynamic but changes the color and texture of the instrument', note='같은 문장이 네 악기 절에 되풀이된다. 이 위치는 호른 절이다')])
e = next(x for x in W('T')['by']['TRP-I-021']['evidence'] if x['source_id'] == 'SRC-ST-10'); t = lib.TXT['st_10']; p = t.find(lib.V.norm(e['excerpt']), t.find('Range = F#2-E5')); assert p > 0
e.update(locator=f'본문 {p}번째 글자부터', note='같은 문장이 여러 악기 절에 되풀이된다. 이 위치는 트럼펫 절이다'); touch('TRP-I-021', '검토 뒤 스스로 찾음. 인용 위치가 호른 절이었다. 같은 문장이 있는 트럼펫 절로 바로잡음')
R = {x['id']: (w, x) for w in DATA.values() for x in w['rl']['rules'] + w['rl']['patch_rules']['rules']}
def rule(i, new=None, why=None, **k):
    w, x = R[i]; x['history'] = [dict(date=D, reason='비교 검토: '+(why or raw['rules'][i]['problem']), previous={'rule': x['rule'], **{q: x.get(q) for q in k}})]; x.update(rule=new or raw['rules'][i]['proposed_rule'], **k); w['rules'].append(i)
rule('TRP-R-09', claims=['TRP-I-022'], layers=['performance'], ai_action='다른 운지나 입술 트릴이 되는지 묻는다. 밸브 수의 숫자로 막지 않는다')
rule('TRP-R-10')
rule('TRE-R-04', '지속음과 약음기 패치에서 한 음 안의 크레셴도는 CC11로 크기만 바뀐다. 음색은 따라오지 않는다.')
rule('HRN-R-03', '나는 음 B1(35)보다 낮은 음은 페달 톤일 수 있다고 표시한다. B♭1(34)은 보통 음역으로 세는 자료도 있다. 더 낮으면 불안정하니 조심하라고 알린다.', 'HRN-I-003의 문장이 바뀌어 맞췄다')
rule('HRN-R-04', note='계산기 zone은 77 위만 가린다. 74 위는 주장의 값이다')
rule('HRN-R-05', '적는 음 C5(나는 음 F4, 65) 위의 음에 여린 셈여림이 붙으면 더 어렵다고 알린다. TOR의 기준이다. 막지 않는다.')
rule('HRN-R-10', ai_action='악보의 음을 옮기지 않는다. 약음기와 다른 소리라고 알린다', note='하프 스토핑은 짚은 음보다 낮아지므로 +와 섞지 않는다(HRN-I-030). 계산기 stopped_finger는 F관의 값이다')
rule('HRN-R-12')
rule('HRE-R-04')
for i in ('TRP-R-05', 'HRN-R-06'): rule(i, R[i][1]['rule'], 'setting이 solo라 합주에서 숨 점검이 빠졌다. 근거는 독주에 한정되지 않는다', setting='any')
for w in DATA.values():
    w['rl']['defaults']['techniques'] = 'application.techniques의 미확인은 "이 음원에서 되는지 확인되지 않음"이다. 악기에서 확인된 연주법은 layers.performance에 있다. 규칙이 연주법을 말할 때는 악보의 표시와 안내로만 쓰고, 음원에서 그 소리가 난다고 하지 않는다'
    w['rl']['defaults']['range'] = 'range_general_midi의 두 끝은 자료가 적은 보통 음역이다. 물리적 한계가 아니다. 값은 conditions와 함께 읽는다'
DATA['horn']['rl']['defaults']['polyphony'] = 'application.polyphony의 why가 "다룬 주장이 없음"이어도 HRN-I-007(멀티포닉스, 조건부)은 techniques에서 다룬다. 보통 연주에서 한 음인지는 확인하지 못했다'
P = {c['id']: (w, c) for w in DATA.values() for c in w['pc']['claims']}
def patch(i, st, why, limits=None):
    w, c = P[i]; c['history'] = [dict(date=D, reason='비교 검토: '+why, previous={k: c[k] for k in ('statement', 'limits')})]; c['statement'] = st; c['limits'] = limits or c['limits']; w['patch'].append(i)
patch('TRP-E-001', raw['patch']['TRP-E-001']['proposed_statement'], raw['patch']['TRP-E-001']['problem'])
patch('HRN-E-001', '음높이는 배음 전체로 구한 값으로 모든 건반이 평균율에서 25센트 안이다(지속음 10.4, 약음기 3.6, 스타카토 21.6센트). 지속음의 33~47번과 약음기의 46~48번은 두 계산법이 한 옥타브 이상 어긋났다. 원본 녹음 46개를 따로 보니 적힌 음의 두 배 높이나 절반 높이로 볼 녹음은 없었다.', '어긋난 까닭을 측정만으로 말할 수 없다. 뒤에 한 옥타브 확인의 결과를 더했다')
for inst, i, name, f in (('trumpet', 'TRP-E-011', '트럼펫', 'tr_sus_export.json'), ('horn', 'HRN-E-010', '호른', 'hn_sus_export.json')):
    w = DATA[inst]; e = json.loads(Path('build/ike_brass/patch/'+f).read_text()); cs = next(iter(next(iter(e['engines'].values()))['patches'].values()))['cases']; assert len(cs) == 10 and sum(v['exports'] for v in cs.values()) == 178 and not any(v['different_from_truth'] or v['reported_done_but_wrong'] for v in cs.values())
    w['pc']['claims'].append(dict(id=i, layer='engine', statement=f'VSCO {name} 지속음으로 열 가지 내보내기 조건에서 178번 내보냈다. 기준 파일과 다른 것도, 끝났다고 했지만 틀린 것도 없었다.', measured_in=[f], limits='지속음 패치 하나의 값이다. 비교 검토 뒤에 더했다')); w['patch'].append(i); (w['B']/'patch'/f).write_text(json.dumps(e, ensure_ascii=False, indent=1)+'\n')
(DATA['horn']['B']/'patch/hn_octave.json').write_text(Path('build/ike_brass/patch/hn_octave.json').read_text())
pk = ''; TX = Path('build/ike_brass/txt')
for inst, w in DATA.items():
    assert not w['r'].BAD, w['r'].BAD
    d = w['d']; d['revision'] = 2; d['revision_history'].append(dict(revision=2, date=D, what='비교 검토 반영. 문장을 고친 주장: '+', '.join(sorted(i for i in w['touched'] if w['by'][i]['wording_rev'] > 1)) + '. 근거나 조건을 더한 주장: '+', '.join(sorted(i for i in w['touched'] if w['by'][i]['wording_rev'] == 1))))
    have = {s['source_id'] for s in d['sources']}; assert not {e['source_id'] for c in d['claims'] for e in c['evidence']} - have, 'source 추가 필요'
    (w['B']/'research.json').write_text(json.dumps(d, ensure_ascii=False, indent=1)); (w['B']/'composition_rules.json').write_text(json.dumps(w['rl'], ensure_ascii=False, indent=1)); (w['B']/'patch/patch_claims.json').write_text(json.dumps(w['pc'], ensure_ascii=False, indent=1))
    RR = {x['id']: x for x in w['rl']['rules'] + w['rl']['patch_rules']['rules']}; need = {x for i in w['rules'] for x in RR[i]['claims'] if x in w['by']}; sup = sorted(need - w['touched'])
    ids = w['touched'] | need
    pk += ike_packet.packet({**d, 'revision': '-'}, TX, ids, 200, 'texts', {e['source_id'] for i in ids for e in w['by'][i]['evidence']}).replace(' (판 -)', '')
    pk += f'\n\n이 묶음에서 {", ".join(sup) or "없음"}은 고치지 않았다. 규칙의 근거로 실었고 함께 판정한다.' + '\n\n# 고친 규칙\n' + '\n'.join(f"{i} [{RR[i]['nature']}, {RR[i]['setting']}]: {RR[i]['rule']} | 할 일: {RR[i]['ai_action']} | 근거: {RR[i]['claims']} | 메모: {RR[i].get('note', '')}" for i in w['rules'])
    pk += '\n\n# 고친 음원 주장과 규칙의 음원 근거(claims에 넣어 답한다)\n' + '\n'.join(f"{c['id']}: {c['statement']} | 한계: {c['limits']}" for c in w['pc']['claims'] if c['id'] in set(w['patch']) | {x for i in w['rules'] for x in RR[i]['claims']}) + '\n\n'
    print(inst, sorted(w['touched']), w['rules'], w['patch'], '함께', sup)
M = json.load(open('build/ike_sessions/p2e1_cmp_in/measurements.json')); oc = json.load(open('build/ike_brass/patch/hn_octave.json'))['rows']
pk += '# 측정값\n' + json.dumps({k: {q: M[k][q] for q in ('pitch', 'neighbour', 'cc_drop_db')} for k in ('tr_sus', 'tr_vib', 'tr_stac', 'tr_straight', 'tr_harmon', 'hn_sus', 'hn_stac', 'hn_mute')}, ensure_ascii=False) + '\n옥타브 확인(녹음, 건반, 앞 수, 뒤 수. 단위 dB). 앞 수는 적힌 음의 홀수 배음이 짝수 배음보다 얼마나 센가이고 -30보다 작으면 두 배 높이의 녹음으로 본다. 뒤 수는 절반 높이에만 있는 배음의 크기이고 -30보다 작으면 절반 높이가 아니다: ' + '; '.join(f"{x['patch'][5:9]} {x['pitch_keycenter']} {x['odd_vs_even_db']} {x['half_vs_whole_db']}" for x in oc)
ex = json.load(open('build/ike_brass/patch/hn_sus_export.json')); pk += '\n내보내기(호른, 트럼펫도 횟수와 결과가 같다): ' + json.dumps({k: [v['exports'], v['different_from_truth'], v['reported_done_but_wrong']] for k, v in next(iter(next(iter(ex['engines'].values()))['patches'].values()))['cases'].items()}, ensure_ascii=False)
(OUT/'packet.md').write_text(pk); print(len(pk.encode()), len(oc))
