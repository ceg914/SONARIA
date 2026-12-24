"""3차 검토를 반영한다. 문장은 바꾸지 않고 빠진 상충과 보류 근거를 적는다. 바뀐 것만 담은 재검토 글을 만든다. 한 번만 돌린다."""
import json, sys
from pathlib import Path
sys.path.insert(0, 'docs/ike/tools'); import ike_packet; import ike_validate as V
F = Path('docs/ike/piano/research.json'); T = Path('build/ike_p2c/txt'); d = json.loads(F.read_text()); assert d['revision'] == 3
by = {c['id']: c for c in d['claims']}; stem = {s['cache_stem']: s['source_id'] for s in d['sources']}
raw = json.loads(Path('build/ike_p2c/c1.json').read_text())
def ev(st, x, sup, note):
    t = V.norm((T / f'{st}.txt').read_text()); i = t.find(V.norm(x)); assert i >= 0, x
    return dict(source_id=stem[st], locator=f'본문 {i}번째 글자부터', read='full', supports=sup, excerpt=V.norm(x), excerpt_type='sentence', found_by='review', note=note)
def hist(c, typ, reason, who, cause):
    c['history'].append({'date': '2026-12-24', 'type': typ, 'from': c['verdict'], 'to': c['verdict'], 'reason': reason, 'by': who, 'criteria_version': 'v4', 'cause': cause})
for i, v in raw['claims'].items():
    c = by[i]; hist(c, 'reviewed', f"3차 비교 검토 판정 {v['verdict']}({c['wording_rev']}번째 문장)", '3차 비교 검토 세션', 'none')
    c['review'].update(state='reviewed', wording_rev=c['wording_rev'], verdict=v['verdict'], ref='docs/ike/piano/review.json#third_review.comparison')
ME = 'P2-C.1 조정 세션'
by['PNO-I-008']['conflicts'].append(dict(value='스타카토에서는 잭이 풀려나지 않는다', source=stem['fpp_III1'], resolved=True,
    reason='원문은 "In both, the jack is not released". KTH는 그랜드에서 스타카토 터치를 재어, 해머가 줄에 닿기 직전에 잭이 물러나고 해머가 자유롭게 움직인다고 적었다. 잰 자료를 따른다. 업라이트의 스타카토를 잰 자료는 없다'))
hist(by['PNO-I-008'], 'evidence_added', '3차 비교 검토: 적지 않은 상충이 있다', ME, 'new_evidence')
for i, e in (('PNO-I-005', ev('tor_piano', 'Music for harp is usually written on a grand staff, similar to piano music.', 'partial', '피아노 악보를 이름으로 말함. 음자리표를 말한 다음 문장은 하프의 것')),
             ('PNO-I-033', ev('fpp_III3', 'Take careful note of the minimum lift necessary for the repetition to work. Those who usually practice on grands should be aware that this lift distance can be almost twice as high for an upright.', 'partial', '두 종류를 함께 말함. 트릴의 설명'))):
    by[i]['evidence'].append(e); hist(by[i], 'evidence_added', '3차 비교 검토: 보류 근거에서 빠진 말을 더함. 판정은 보류 그대로', ME, 'new_evidence')
c = by['PNO-I-029']; c['needed'] = '3차 비교 검토는 FPP와 KTH(kth_aske_measure)로 기준을 채운다고 보았다. 다음 개정에서 댐퍼가 없는 맨 위쪽 음의 예외를 붙여 승인 절차를 밟을 후보다. 이번 판에서는 승인하지 않았다'
d['revision'] = 4; d['revision_history'].append(dict(revision=4, date='2026-12-24', what='3차 비교 검토(P2-C.1) 반영. 문장과 판정은 그대로. PNO-I-008에 상충 하나, PNO-I-005·033의 보류 근거에 인용 하나씩을 더함'))
F.write_text(json.dumps(d, ensure_ascii=False, indent=1))
v = json.load(open('docs/ike/schema/ike_voice_states.json')); vc = {c['id']: c for c in json.load(open('docs/ike/cello/research.json'))['claims']}
IDS = {'PNO-I-008'}; p = ike_packet.packet({**d, 'revision': '-'}, T, IDS, 260, 'texts', {e['source_id'] for e in by['PNO-I-008']['evidence']}).replace(' (판 -)', '')
t = V.norm((T / 'kth_aske_measure.txt').read_text()); a = t.find('Much later, only a few milliseconds')
p += f"\n\n# 상충 칸의 근거\nFPP: ⟦{ev('fpp_III1', 'In both, the jack is not released; in hard staccato, the finger moves down and up much more rapidly.', 'no', '')['excerpt']}⟧\nKTH(그랜드, 스타카토 터치 측정): ⟦{t[a:a+420]}⟧\n상충 기록: {json.dumps(by['PNO-I-008']['conflicts'], ensure_ascii=False)}\n"
p += f"\n\n# 동시 발음 상태 선언\n주장 ID 자리에 `voices.cello`, `voices.inherited`를 쓴다.\n- voices.cello: {json.dumps(v['instruments']['cello'], ensure_ascii=False)}\n" + ''.join(f"  - {i} [{vc[i]['verdict']}] {vc[i]['statement']} | 조건 {vc[i]['conditions']} | 범위 {vc[i]['scope']}\n" for i in ('VCL-I-013', 'VCL-I-016'))
p += f"- voices.inherited(그랜드·업라이트 데이터만 따로 읽을 때의 안내): {v['inherited']}\n  - 공통 데이터의 상태: {json.dumps(v['instruments']['piano'], ensure_ascii=False)}\n"
o = Path('build/ike_sessions/p2c1_re_in'); o.mkdir(parents=True, exist_ok=True); (o / 'packet.md').write_text(p); print(len(p))
