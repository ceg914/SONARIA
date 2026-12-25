"""비교 검토를 반영한다(research 2판, 규칙, 음원 주장). 바뀐 것과 그 근거만 담은 재검토 묶음을 만든다. 1판에서 한 번만 돌린다."""
import json, sys
from pathlib import Path
sys.path.insert(0, 'docs/ike/tools'); sys.path.insert(0, 'docs/ike/archive/p2e2_build'); import ike_packet; import lib
D, ME = '2026-12-25', '본 조사 세션'; raw = json.loads(Path('build/ike_brass2/compare.json').read_text()); a = raw['claims']; OUT = Path('build/ike_sessions_e2/p2e2_re_in'); OUT.mkdir(parents=True, exist_ok=True)
DATA = {}
for inst in ('trombone', 'tuba'):
    B = Path(f'docs/ike/{inst}'); d, rl, pc = (json.loads((B/f).read_text()) for f in ('research.json', 'composition_rules.json', 'patch/patch_claims.json')); assert d['revision'] == 1
    r = lib.R(inst); r.C = d['claims']; by = {c['id']: c for c in d['claims']}; DATA[inst] = dict(B=B, d=d, rl=rl, pc=pc, r=r, by=by, touched=set(), rules=[], patch=[])
    for i, v in a.items():
        if i in by: by[i]['history'].append(dict(date=D, type='reviewed', **{'from': by[i]['verdict'], 'to': by[i]['verdict']}, reason=f"비교 검토 판정 {v['verdict']}(1번째 문장)", by='비교 검토 세션', criteria_version='v4', cause='none')); by[i]['review'].update(state='reviewed', wording_rev=by[i]['wording_rev'], verdict=v['verdict'], ref=f'docs/ike/{inst}/review.json#comparison')
W = lambda i: DATA['trombone' if i[:2] == 'TB' else 'tuba']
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

T, U = DATA['trombone']['r'].ev, DATA['tuba']['r'].ev
def cond(i, reason, new):
    w = W(i); c = w['by'][i]; old = dict(conditions=list(c['conditions'])); c['conditions'] = new; w['touched'].add(i); hist(c, 'reviewed', '비교 검토: '+reason+'. 문장은 그대로', old)
FAL = 'Skilled players can produce "falset" notes between these, but the sound is relatively weak and not usually used in performance.'
fam = lambda i, **k: dict(family='금관악기', includes={'trombone': 'Trombone: Tenor most common.', 'tuba': 'Tuba: BBb& CC Tuba most common.'}[i], exceptions='받아 둔 이 자료에서 이 악기를 예외로 드는 말을 찾았고 없었다')
TG = 'Articulated (tongued) Default playing with no phrase markings'
restate('TBN-I-003', 'falset 음의 예외가 빠졌다', '페달 톤과 falset 음을 빼면, 슬라이드 자리로 내는 가장 낮은 음은 E2(40)이다.', add=[T('wiki_Trombone', FAL, 'partial')])
restate('TBN-I-006', '값에서 B1(35)이 빠졌고 falset 음의 예외가 없었다', 'F 밸브가 없는 테너는 슬라이드 자리로는 7번의 E2와 1번의 페달 B♭1 사이(B1~E♭2)가 빈다. TOR는 C2에서 E♭2까지의 음이 없다고 적는다. 백과는 숙련자가 이 사이를 약한 falset 음으로 낼 수 있으나 보통 연주에는 쓰지 않는다고 한다.', value=[35, 39], add=[T('wiki_Trombone', FAL, 'partial')])
c = DATA['trombone']['by']['TBN-I-006']; c['counter_search'] = c['counter_search'].replace('백과가 숙련자는 더 낮은 falset 음도 낸다고 한다. 빈 음을 채운다는 말은 아니다', '백과가 숙련자는 이 사이의 음을 약한 falset으로 낸다고 한다. 문장에 적었다'); assert '문장에 적었다' in c['counter_search']; c['notes'] = 'TOR는 F 밸브로도 B1은 쉽게 나지 않는다고 따로 적는다'
cond('TBN-I-005', "TOR의 'may be comfortable'보다 단정적이었다", ['낼 수 있는 음의 끝이 아니다. TOR는 전문 주자가 D5 위까지 편할 수도 있으나 조심스럽게 불기 쉽다고 한다'])
restate('TBN-I-018', '입술이 지친다는 말은 TOR 하나의 것이다', value='무리하게 이어 쓰지 않음')
touch('TBN-I-020', '음마다 혀를 쓴다고 직접 말한 단체가 하나였다. Stevens의 표를 더했다', [T('st_08a', TG, 'yes', 'table_value', fam=fam('trombone'))])
restate('TBN-I-026', '두 단체가 말하는 흉내의 방법이 다르다')
restate('TBN-I-030', '숨을 세게 넣는다는 말은 Stevens 하나의 것이다')
touch('TBN-I-032', '음색 변화를 직접 말한 백과의 문장을 더했다', [T('wiki_Trombone', 'A variety of mutes can be used with the trombone to alter its timbre.')])
restate('TBN-I-035', '알토는 드물다는 말과 어긋났다', value='금관악기, 테너가 표준', add=[T('hug_trombones', 'Trombones come in three main sizes: alto, tenor and bass.'), T('hug_trombones', 'The alto is relatively rare and is pitched a fourth higher than the tenor.')])
restate('TUB-I-003', "Yamaha의 말은 '주된 조'다")
restate('TUB-I-019', '입술이 지친다는 말은 TOR 하나의 것이다', value='무리하게 이어 쓰지 않음')
touch('TUB-I-020', '음마다 혀를 쓴다고 직접 말한 단체가 하나였다. Stevens의 표를 더했다', [U('st_08a', TG, 'yes', 'table_value', fam=fam('tuba'))])
restate('TUB-I-023', '트레몰로의 말이 트릴의 조건에 섞였고, Stevens의 말은 뭉개진다는 뜻이 아니다', '트릴을 낸다. Philharmonia는 가장 낮은 음역의 트릴이 몹시 뭉개진다고 한다. Stevens는 낮은 음역에서는 강한 우르릉거림, 높은 음역에서는 더 장중한 물결이 되는 효과라고 적는다.', cond=['가장 낮은 음역에서는 몹시 뭉개진다(Philharmonia)'], add=[U('st_10', 'yielding a very intense ruumbling in the lower registers and a more majestic undulation in the upper registers')])
cond('TUB-I-028', '원문은 주자에게 따로 요청하라는 말이다', ['주자에게 약음기를 가져오라고 따로 요청해야 한다(Stevens)'])
restate('TUB-I-029', "'초로 적은 값은 없다'는 조건이 틀렸다", '약음기를 끼우고 빼는 데 시간이 오래 걸린다. TOR는 다른 금관보다 훨씬 오래 걸린다고 한다.', cond=['TOR는 금관 약음기를 끼우는 데 길게는 10초, 튜바는 그보다 더 걸린다고 적는다. 튜바의 초 값은 없다'], add=[U('tor_introduction', 'It takes up to 10 seconds to securely place a mute in the instrument (longer for tuba)')])
touch('TUB-I-033', "Philharmonia의 선율 문장은 유포늄을 넣은 '튜바들'의 말이다", cond=['선율을 말한 Philharmonia의 문장은 유포늄까지 넣은 튜바족 이야기다'])
R = {x['id']: (w, x) for w in DATA.values() for x in w['rl']['rules'] + w['rl']['patch_rules']['rules']}
def rule(i, new=None, why=None, **k):
    w, x = R[i]; x['history'] = [dict(date=D, reason='비교 검토: '+(why or raw['rules'][i]['problem']), previous={'rule': x['rule'], **{q: x.get(q) for q in k}})]; x.update(rule=new or raw['rules'][i]['proposed_rule'], **k); w['rules'].append(i)

rule('TBN-R-02')
rule('TBN-R-06', '안 되는 글리산도는 흉내로 처리할 수 있다고 알린다. 가까운 음까지 미끄러진 뒤 건너뛰거나(Philharmonia), 립 글리산도와 슬라이드 글리산도를 합친다(TOR).', 'TBN-I-026의 문장이 바뀌어 맞췄다')
rule('TBN-R-10', '금관은 몸에 부담이 크니 쉬지 않고 이어지는 파트에는 쉬는 자리를 제안한다.', 'TBN-I-018의 문장이 바뀌어 맞췄다')
rule('TBP-R-01', 'VSCO 지속음과 비브라토는 4.7~7초쯤에서 녹음이 끝난다. 더 긴 음은 소리가 없어진다.')
rule('TBP-R-02')
rule('TBP-R-04')
rule('TBP-R-06', '지속음의 36번은 velocity 63에서 갑자기 10.1 dB 작아진다. 같은 녹음을 쓰는 34~37번도 그럴 수 있다.', ai_action='36번 근처의 세기를 피하는 안을 낸다. 34·35·37번은 재지 않았다고 알린다. 음원 파일은 고치지 않는다')
rule('TUB-R-05', '숨 쉴 자리를 트럼펫보다 자주 두는지 살핀다.', setting='any')
rule('TUB-R-06', '금관은 몸에 부담이 크니 쉬지 않고 이어지는 파트에는 쉬는 자리를 제안한다.', ai_action='다른 파트에 나누는 안을 낸다. 몇 초까지라고 말하지 않는다')
rule('TUB-R-09', '가장 낮은 음역의 트릴은 몹시 뭉개질 수 있다고 알린다. 트레몰로는 느리고 효과가 적다고 알린다.')
rule('TUB-R-11', ai_action='두 평을 함께 알린다')
rule('TUP-R-01', 'VSCO 지속음은 3.5~5.2초쯤에서 녹음이 끝난다. 더 긴 음은 소리가 없어진다.')
rule('TUP-R-05')
rule('TUP-R-06', '지속음에서 한 음 안의 크레셴도는 CC11로 크기만 바뀐다. 음을 겹쳐도 레가토로 이어지지 않는다.', '잰 것은 지속음이다')
for n, w in DATA.items():
    w['rl']['defaults']['techniques'] = 'application.techniques의 미확인은 "이 음원에서 되는지 확인되지 않음"이다. 악기에서 확인된 연주법은 layers.performance에 있다. 규칙이 연주법을 말할 때는 악보의 표시와 안내로만 쓰고, 음원에서 그 소리가 난다고 하지 않는다'
    w['rl']['defaults']['notation'] = 'application.notation이 미확인이어도 이조와 음자리표는 '+('TBN' if n == 'trombone' else 'TUB')+'-I-001을 따른다'
DATA['trombone']['rl']['defaults']['range'] = 'range_general_midi는 위끝(TBN-I-004)이 보류라 배포 값이 비어 있다. 아래끝은 TBN-I-003(40), F 밸브 없이 빈 음은 TBN-I-006(35~39)을 쓴다. 페달 톤 32~34는 두 단체가 함께 든 구간이고 낼 수 있는 페달 톤의 전부가 아니다'
DATA['tuba']['rl']['defaults']['range'] = 'range_general_midi 26~65는 베이스·콘트라베이스 튜바의 값이다. 유포늄에 쓰지 않는다. 물리적 한계가 아니며 conditions와 함께 읽는다'
P = {c['id']: (w, c) for w in DATA.values() for c in w['pc']['claims']}
def patch(i, st, why, limits=None):
    w, c = P[i]; c['history'] = [dict(date=D, reason='비교 검토: '+why, previous={k: c[k] for k in ('statement', 'limits')})]; c['statement'] = st; c['limits'] = limits or c['limits']; w['patch'].append(i)

SEC = '녹음의 길이다. 앞의 값은 마지막 소리가 난 때(last_sound_s), 뒤의 값은 봉우리보다 40 dB 작아진 때(max_sustain_s)다. 세 건반의 값이고, 연주자가 한 숨에 불 수 있는 시간이 아니다'
patch('TBN-E-002', '끝까지 눌러도 지속음은 4.7~7.0초, 비브라토는 5.3~6.9초에 소리가 끝난다. 40 dB 작아지는 때는 지속음 4.2~6.5초, 비브라토 4.3~5.7초다.', '검토 묶음에 last_sound_s가 빠져 값을 확인할 수 없었다. 두 값을 함께 적었다', SEC)
patch('TUB-E-002', '끝까지 눌러도 지속음은 3.5~5.2초에 소리가 끝난다. 40 dB 작아지는 때는 3.2~4.4초다.', '검토 묶음에 last_sound_s가 빠져 값을 확인할 수 없었다. 두 값을 함께 적었다', SEC)
patch('TBN-E-005', '세게 칠수록 작아지는 자리가 있다. velocity 63의 층 경계에서 지속음의 36번은 10.1 dB, 스타카토의 36·52·67번은 4.8~5.3 dB 작아진다.', raw['patch']['TBN-E-005']['problem'])
patch('TUB-E-001', raw['patch']['TUB-E-001']['proposed_statement'], raw['patch']['TUB-E-001']['problem'])
for inst, i, name, f in (('trombone', 'TBN-E-010', '트롬본', 'tb_sus_export.json'), ('tuba', 'TUB-E-009', '튜바', 'tu_sus_export.json')):
    w = DATA[inst]; e = json.loads(Path('build/ike_brass2/patch/'+f).read_text()); cs = next(iter(next(iter(e['engines'].values()))['patches'].values()))['cases']; assert len(cs) == 10 and sum(v['exports'] for v in cs.values()) == 178 and not any(v['different_from_truth'] or v['reported_done_but_wrong'] for v in cs.values())
    w['pc']['claims'].append(dict(id=i, layer='engine', statement=f'VSCO {name} 지속음으로 열 가지 내보내기 조건에서 178번 내보냈다. 기준 파일과 다른 것도, 끝났다고 했지만 틀린 것도 없었다.', measured_in=[f], limits='지속음 패치 하나의 값이다. 비교 검토 뒤에 더했다')); w['patch'].append(i); (w['B']/'patch'/f).write_text(json.dumps(e, ensure_ascii=False, indent=1)+'\n')
pk = ''; TX = Path('build/ike_brass2/txt')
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
M = json.load(open('build/ike_sessions_e2/p2e2_cmp_in/measurements.json'))
PJ = lambda n, k: json.load(open(f'build/ike_brass2/patch/{n}.json'))['render_checks'][k]['by_keyswitch']['None']
pk += '# 측정값\n' + json.dumps(M, ensure_ascii=False) + '\n끝까지 눌렀을 때 [마지막 소리(초), 봉우리보다 40 dB 작아진 때(초)]: ' + json.dumps({n: {k: [v['last_sound_s'], v['max_sustain_s']] for k, v in PJ(n, 'PE-07')['keys'].items()} for n in ('tb_sus', 'tb_vib', 'tu_sus')})
for n in ('tb_sus', 'tu_sus'):
    ex = json.load(open(f'build/ike_brass2/patch/{n}_export.json')); pk += f'\n내보내기({n}) [횟수, 다름, 끝났다고 했으나 틀림]: ' + json.dumps({k: [v['exports'], v['different_from_truth'], v['reported_done_but_wrong']] for k, v in next(iter(next(iter(ex['engines'].values()))['patches'].values()))['cases'].items()}, ensure_ascii=False)
B = json.load(open('docs/ike/common/brass.json'))
for c in B['candidates']:
    if c['id'] == 'BRS-06': c['watch'] = '트럼펫·호른·트롬본은 금관 전체를 말하는 자료뿐이다. 튜바 주장(TUB-I-016)은 숨이 많이 든다는 것이지 악보에 쉴 자리를 두라는 말이 아니다. 정도는 옮기지 않는다'
    if c['id'] == 'BRS-07': c['watch'] = '트롬본은 Philharmonia 하나, 튜바는 TOR 하나가 말한다. TOR는 튜바의 음색 변화가 다른 금관보다 작다고 한다'
    if c['id'] == 'BRS-09': c['watch'] = '트롬본과 튜바에서 입술이 지친다고 말한 단체는 TOR 하나다. 쉬는 시간의 숫자는 없다'
json.dump(B, open('docs/ike/common/brass.json', 'w'), ensure_ascii=False, indent=1)
pk += '\n\n# 공통 후보(판정하지 않아도 된다)\n' + '\n'.join(f"{c['id']} {c['statement']} 공통 {c['common']}" for c in B['candidates'])
(OUT/'packet.md').write_text(pk); print(len(pk.encode()))
