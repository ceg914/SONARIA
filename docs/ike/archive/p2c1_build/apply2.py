"""재검토가 찾은 빈 근거를 채운다(PNO-I-008의 '친 뒤 튕겨 나온다'). 문장은 그대로다. 한 번만 돌린다."""
import json, sys
from pathlib import Path
sys.path.insert(0, 'docs/ike/tools'); import ike_packet; import ike_validate as V
F = Path('docs/ike/piano/research.json'); T = Path('build/ike_p2c/txt'); d = json.loads(F.read_text()); assert d['revision'] == 4 and len(d['revision_history'][-1]['what']) < 200
c = next(x for x in d['claims'] if x['id'] == 'PNO-I-008'); stem = {s['cache_stem']: s['source_id'] for s in d['sources']}
def ev(st, x, note):
    t = V.norm((T / f'{st}.txt').read_text()); i = t.find(V.norm(x)); assert i >= 0, x
    return dict(source_id=stem[st], locator=f'본문 {i}번째 글자부터', read='full', supports='partial', excerpt=V.norm(x), excerpt_type='sentence', found_by='review', note=note)
c['evidence'] += [ev('fpp_II24', 'the hammer immediately bounces off the strings.', '친 뒤의 움직임을 말함'),
    ev('kth_aske_measure', 'Almost immediately after the hammer-string contact has ceased, the hammer returns, first making contact with the repetition lever before it is checked.', '친 뒤의 움직임을 말함. 그랜드를 잰 글'),
    ev('eu_11_2', 'Now, the hammer bounces off after roughly one period of the string vibration', '친 뒤의 움직임을 말함. 해머와 줄의 계산')]
for typ, reason, who, cause in (('reviewed', "3차 재검토 판정 hold: '친 뒤 튕겨 나온다'를 받치는 인용문이 없다", '3차 재검토 세션', 'none'), ('evidence_added', '받아 둔 본문에서 친 뒤의 움직임을 말한 인용 셋을 더함. 문장은 그대로', 'P2-C.1 조정 세션', 'new_evidence')):
    c['history'].append({'date': '2026-12-24', 'type': typ, 'from': 'approved', 'to': 'approved', 'reason': reason, 'by': who, 'criteria_version': 'v4', 'cause': cause})
d['revision_history'][-1]['what'] += ". 재검토가 PNO-I-008의 근거 빠짐을 찾아 인용 셋을 더함"
F.write_text(json.dumps(d, ensure_ascii=False, indent=1))
p = ike_packet.packet({**d, 'revision': '-'}, T, {'PNO-I-008'}, 260, 'texts', {e['source_id'] for e in c['evidence']}).replace(' (판 -)', '')
o = Path('build/ike_sessions/p2c1_re2_in'); o.mkdir(parents=True, exist_ok=True); (o / 'packet.md').write_text(p); print(len(p))
