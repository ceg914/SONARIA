"""첫 재검토를 반영하고(research 3판) 둘째 재검토 묶음을 만든다. 2판에서 한 번만 돌린다. 재검토는 여기까지다."""
import json, sys
from pathlib import Path
sys.path.insert(0, 'docs/ike/tools'); import ike_packet; import ike_validate as V
D, ME = '2026-12-25', '본 조사 세션'; rr = json.loads(Path('build/ike_brass/reread.json').read_text()); DATA = {}; OUT = Path('build/ike_sessions/p2e1_re2_in'); OUT.mkdir(parents=True, exist_ok=True)
for inst in ('trumpet', 'horn'):
    B = Path(f'docs/ike/{inst}'); d, rl, pc = (json.loads((B/f).read_text()) for f in ('research.json', 'composition_rules.json', 'patch/patch_claims.json')); assert d['revision'] == 2
    by = {c['id']: c for c in d['claims']}; DATA[inst] = dict(B=B, d=d, rl=rl, pc=pc, by=by, t=[], r=[], p=[])
    for i, v in rr['claims'].items():
        if i in by: by[i]['history'].append({'date': D, 'type': 'reviewed', 'from': by[i]['verdict'], 'to': by[i]['verdict'], 'reason': f"재검토 판정 {v['verdict']}({by[i]['wording_rev']+1}번째 문장)", 'by': '재검토 세션 1', 'criteria_version': 'v4', 'cause': 'none'}); by[i]['review'].update(state='reviewed', wording_rev=by[i]['wording_rev'], verdict='cannot_verify' if v['verdict'] == 'hold' else v['verdict'], ref=f'docs/ike/{inst}/review.json#reread')
W = lambda i: DATA['trumpet' if i[0] == 'T' else 'horn']
def ch(i, why, st=None, cond=None, verdict=None, listed=True, **k):
    w = W(i); c = w['by'][i]; prev = {q: c.get(q) for q in ('statement', 'conditions', 'approved_value')}; frm = c['verdict']; ps = c['statement']
    if st: c['statement'] = st; c['wording_rev'] += 1; c['review'].update(state='unreviewed')
    if cond is not None: c['conditions'] = cond
    if verdict: c['verdict'] = verdict
    c.update(k); c['history'].append({'date': D, 'type': 'restated' if st else 'reviewed', 'from': frm, 'to': c['verdict'], 'reason': '재검토: '+why, 'by': ME, 'criteria_version': 'v4', 'cause': 'none', 'previous': prev, **({'previous_statement': ps} if st else {})}); listed and w['t'].append(i)
ps = lambda i: rr['claims'][i]['proposed_statement']; why = lambda i: rr['claims'][i]['problem']
ch('TRP-I-013', why('TRP-I-013'), verdict='held', approved_value=None, listed=False, hold_reason='insufficient_sources', needed='높을수록 커지고 보표 위에서 여리게 불기 어렵다고 직접 말하는 비백과 단체 하나 더. 지금은 TOR뿐이다')
for e in W('T')['by']['TRP-I-013']['evidence']: e.update(supports='yes' if e['source_id'] == 'SRC-TOR-TRUMPET' else 'partial')
for i in ('TRP-I-015', 'TRP-I-021', 'TRP-I-022', 'HRN-I-002', 'HRN-I-004', 'HRN-I-015', 'HRN-I-027'): ch(i, why(i), ps(i), **({'cond': ['옛 방식으로 적은 낮은음자리표에만 쓴다. 20세기 악보에도 남아 있어 작곡 연도만으로 정하지 않는다']} if i == 'HRN-I-002' else {}))
W('H')['by']['HRN-I-002']['scope'] = '옛 방식으로 적은 악보. 지금 새로 쓰는 악보에는 쓰지 않는다'
ch('HRN-I-020', why('HRN-I-020'), '더블·트리플 텅잉으로 매우 빠른 반복음을 낼 수 있다. TOR는 빠른 악구가 호른에 잘 맞지 않고, 중저음역과 저음역은 반응이 느리다고 한다.', cond=['중저음역과 저음역은 반응이 느려 날렵한 텅잉에 어울리지 않는다(TOR)'])
ch('HRN-I-028', '조건에 Stevens가 반음이라고 한다고 적었으나 원문에 없다', cond=['B♭관의 폭은 Yamaha 한 단체의 말이다. TOR는 관을 나누지 않고 반음이라고 한다'])
e = {**next(x for x in W('T')['by']['TRP-I-013']['evidence'] if x['excerpt'].startswith('In the highest register')), 'supports': 'yes'}; W('T')['by']['TRP-I-017']['evidence'].append(e); ch('TRP-I-017', '높은 음이 힘들다는 둘째 단체의 근거를 이 주장에도 달았다')
R = {x['id']: (w, x) for w in DATA.values() for x in w['rl']['rules'] + w['rl']['patch_rules']['rules']}
def rule(i, new=None, reason=None, **k):
    w, x = R[i]; x.setdefault('history', []).append(dict(date=D, reason='재검토: '+(reason or rr['rules'][i]['problem']), previous={'rule': x['rule'], **{q: x.get(q) for q in k}})); x.update(rule=new or rr['rules'][i]['proposed_rule'], **k); w['r'].append(i)
for i in ('TRP-R-05', 'HRN-R-06', 'HRE-R-04', 'TRP-R-09', 'HRN-R-10', 'HRN-R-12'): rule(i)
rule('HRN-R-04', 'TOR에 따르면 나는 음 D5(74) 위로는 높아질수록 힘과 안정이 줄어든다고 알린다. F5(77) 위는 자료가 적은 위끝을 넘는다고 표시한다. 막지 않는다.', ai_action='음을 낮추거나 다른 악기에 주는 안을 낸다')
rule('TRE-R-04', '지속음과 약음기 패치에서 한 음 안의 크레셴도는 CC11로 크기만 바뀐다. 재어 보니 CC11을 바꿔도 음색(중심 주파수)은 그대로였다.', '음색을 잰 값이 묶음에 없어 확인할 수 없다고 했다. 잰 값(중심 주파수 비 1.0)이 있어 문장에 밝혔다')
w, x = R['TRP-R-04']; w['rl']['rules'].remove(x); w['rl']['unconfirmed'].append(dict(topic='높은 음과 여린 소리(전 TRP-R-04)', why='근거 주장 TRP-I-013이 재검토에서 보류로 바뀌어 규칙에서 뺐다. 단체 하나(TOR)뿐이다', enforcement='none', claims=['TRP-I-013'], if_user_asks='TOR 한 단체의 말이라고 답한다'))
P = {c['id']: (w, c) for w in DATA.values() for c in w['pc']['claims']}
def patch(i, st, reason, limits=None): w, c = P[i]; c.setdefault('history', []).append(dict(date=D, reason='재검토: '+reason, previous={k: c[k] for k in ('statement', 'limits')})); c.update(statement=st, limits=limits or c['limits']); w['p'].append(i)
patch('TRP-E-005', '누르는 동안 CC11과 CC7은 크기만 바꾸고(127에서 40으로 20.1 dB, 중심 주파수 비 1.0) CC1은 반응이 없다.', '음색의 측정값을 문장에 밝히고, 재지 않은 CC까지 말하던 한계를 좁혔다', '지속음 패치 넷(약음기 둘 포함)의 값이다. 다른 CC는 재지 않았다. 스타카토는 짧아서 판정하지 않는다')
patch('HRN-E-001', ps('HRN-E-001').replace('두 계산법이 어긋났다', '두 계산법이 한 옥타브 이상 어긋났다'), why('HRN-E-001')); patch('HRN-E-004', ps('HRN-E-004'), why('HRN-E-004'))
TX = Path('build/ike_brass/txt'); pk = ''
for inst, w in DATA.items():
    d = w['d']; d['revision'] = 3; d['revision_history'].append(dict(revision=3, date=D, what='첫 재검토 반영. 고친 주장: '+', '.join(w['t'])+('. 보류로 내린 주장: TRP-I-013' if inst == 'trumpet' else '')))
    for f, o in (('research.json', d), ('composition_rules.json', w['rl']), ('patch/patch_claims.json', w['pc'])): (w['B']/f).write_text(json.dumps(o, ensure_ascii=False, indent=1))
    ids = set(w['t']); pk += ike_packet.packet({**d, 'revision': '-'}, TX, ids, 70, 'texts', {e['source_id'] for i in ids for e in w['by'][i]['evidence']}).replace(' (판 -)', ''); RR = {x['id']: x for x in w['rl']['rules'] + w['rl']['patch_rules']['rules']}
    pk += '\n\n# 고친 규칙\n' + '\n'.join(f"{i}: {RR[i]['rule']} | 할 일: {RR[i]['ai_action']} | 근거: {RR[i]['claims']}" for i in w['r']) + '\n\n# 고친 음원 주장(claims에 넣어 답한다)\n' + '\n'.join(f"{i}: {P[i][1]['statement']} | 한계: {P[i][1]['limits']}" for i in w['p']) + '\n\n'
    if inst == 'horn': pk += '# 규칙 HRN-R-12의 근거 HRN-I-025의 인용문\n' + ' / '.join(f"{e['source_id'][4:]}: ⟦{e['excerpt']}⟧" for e in w['by']['HRN-I-025']['evidence']) + '\n'
    print(inst, w['t'], w['r'], w['p'])
M = json.load(open('build/ike_sessions/p2e1_cmp_in/measurements.json')); cc = {n: {c: [(v['drop_db'], v['centroid_ratio']) for v in json.load(open(f'docs/ike/trumpet/patch/bp_{n}.json'))['tests']['BP-02'][c]['keys'].values()] for c in ('CC11', 'CC7', 'CC1')} for n in ('tr_sus', 'tr_vib', 'tr_straight', 'tr_harmon')}
dis = {n: {k: v for k, v in json.load(open(f'docs/ike/horn/patch/{n}.json'))['render_checks']['PE-02']['by_keyswitch']['None']['methods_disagree'].items()} for n in ('hn_sus', 'hn_mute')}
pk += '# 측정값\nCC를 127에서 40으로 바꿨을 때 (줄어든 dB, 중심 주파수 비): ' + json.dumps(cc) + '\n호른 음높이와 이웃 차: ' + json.dumps({k: {q: M[k][q] for q in ('pitch', 'neighbour')} for k in ('hn_sus', 'hn_stac', 'hn_mute')}, ensure_ascii=False) + '\n두 계산법이 어긋난 건반의 값: ' + json.dumps(dis, ensure_ascii=False)[:1500] + '\n녹음 46개의 옥타브 확인은 앞 재검토가 값과 맞다고 했다.'
(OUT/'packet.md').write_text(pk); print(len(pk.encode()))
