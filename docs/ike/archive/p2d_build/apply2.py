"""재검토를 반영하고 둘째 재검토 묶음을 만든다. 한 번만 돌린다."""
import json, sys
from pathlib import Path
sys.path.insert(0, 'docs/ike/tools'); import ike_packet; import ike_validate as V
B = 'docs/ike/timpani/'; F, RF = Path(B+'research.json'), Path(B+'composition_rules.json'); T = Path('build/ike_timpani/txt'); d, rl = json.loads(F.read_text()), json.loads(RF.read_text())
by = {c['id']: c for c in d['claims']}; raw = json.loads(Path('build/ike_timpani/reread.json').read_text()); assert len(d['revision_history']) == 2 and not any(h['by'] == '재검토 세션' for h in by['TMP-I-013']['history'])
def hist(c, typ, reason, who='본 조사 세션', **k): c['history'].append({'date': '2026-12-24', 'type': typ, 'from': c['verdict'], 'to': c['verdict'], 'reason': reason, 'by': who, 'criteria_version': 'v4', 'cause': 'none', **k})
CH = ('TMP-I-013', 'TMP-I-014', 'TMP-I-006', 'TMP-I-033', 'TMP-I-001', 'TMP-I-003', 'TMP-I-023', 'TMP-I-024', 'TMP-I-025')
for i in CH:
    c, v = by[i], raw['claims'][i]; hist(c, 'reviewed', f"재검토 판정 {v['verdict']}({c['wording_rev']}번째 문장)", '재검토 세션'); c['review'].update(state='reviewed', wording_rev=c['wording_rev'], verdict=v['verdict'], ref='docs/ike/timpani/review.json#reread')
def restate(i, reason, **new):
    c = by[i]; old = {k: c[k] for k in new}; c.update(new); c['wording_rev'] += 1; c['review'].update(state='unreviewed'); hist(c, 'restated', reason, previous_statement=old['statement'] if 'statement' in old else c['statement'], previous=old)
restate('TMP-I-013', '재검토: 다른 북과 견준 말을 받치는 인용문이 없다. 비교를 뺌', statement=raw['claims']['TMP-I-013']['proposed_statement'], scope='[한 대] 현대 페달 팀파니')
restate('TMP-I-014', "재검토: '잰 악기 두 대'는 한 자료에서만 확인된다. '두 자료가 적은 값'으로 바꿈", scope='[한 대] 현대 페달 팀파니. 두 자료가 적은 값이며, 귀에 들리는 음높이가 어느 진동인지는 정하지 않는다', conditions=['두 자료가 적은 값이다. 악기와 조율에 따라 달라질 수 있다'])
c = by['TMP-I-006']; hist(c, 'reviewed', '값의 표기를 고침. 재검토: 값만 읽으면 무엇이 가능한지 알 수 없다. 문장은 그대로', previous=dict(value=c['approved_value'])); c['approved_value'] = '세트의 여러 대를 함께 쳐 둘 이상의 음을 냄: 가능'
d['revision_history'][-1]['what'] += '. 재검토 반영으로 TMP-I-013에서 비교를 빼고 014의 범위와 조건을 좁힘'
F.write_text(json.dumps(d, ensure_ascii=False, indent=1))
r = next(x for x in rl['rules'] if x['id'] == 'TMP-R-03'); r['history'].append(dict(date='2026-12-24', reason='재검토: 다른 북에 맡기는 안의 근거로 TMP-I-025를 더함', previous=dict(claims=list(r['claims'])))); r['claims'].append('TMP-I-025'); r['layers'] = sorted({by[x]['layer'] for x in r['claims']}); RF.write_text(json.dumps(rl, ensure_ascii=False, indent=1))
IDS = {'TMP-I-013', 'TMP-I-014', 'TMP-I-006'}; p = ike_packet.packet({**d, 'revision': '-'}, T, IDS, 220, 'texts', {e['source_id'] for i in IDS for e in by[i]['evidence']}).replace(' (판 -)', '')
p += '\n\n# 배포되는 값\n' + '\n'.join(f"{i}: {by[i]['approved_value']}" for i in sorted(IDS)) + f"\n\n# 고친 규칙\nTMP-R-03 [{r['enforcement']}]: {r['rule']} | 할 일: {r['ai_action']} | 메모: {r['note']}\n근거(이미 검토됨. 판정하지 않는다):\n" + '\n'.join(f"{i} {by[i]['statement']}" for i in r['claims'])
o = Path('build/ike_sessions/p2d_re2_in'); o.mkdir(parents=True, exist_ok=True); (o/'packet.md').write_text(p); print(len(p))
