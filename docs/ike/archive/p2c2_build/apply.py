"""2차 검토에서 틀렸다고 나온 문장 셋과 근거 하나를 고치고, 바뀐 것만 담은 재검토 묶음을 만든다. 한 번만 돌린다."""
import json, shutil, sys
from pathlib import Path
sys.path.insert(0, 'docs/ike/tools'); import ike_packet; import ike_validate as V
F = Path('docs/ike/piano/research.json'); T = Path('build/ike_p2c2/txt'); d = json.loads(F.read_text()); assert d['revision'] == 2
by = {c['id']: c for c in d['claims']}; src = {s['source_id']: s for s in d['sources']}
def ev(sid, x, sup, note):
    t = V.norm((T / f"{src[sid]['cache_stem']}.txt").read_text()); i = t.find(V.norm(x)); assert i >= 0, (sid, x)
    return dict(source_id=sid, locator=f'본문 {i}번째 글자부터', read='full', supports=sup, excerpt=x, excerpt_type='sentence', found_by='review', note=note)
def hist(c, typ, reason, by_, cause, **k):
    c['history'].append(dict(date='2026-12-24', type=typ, reason=reason, by=by_, criteria_version='v4', cause=cause, **{'from': 'approved', 'to': 'approved'}, **k))
raw = json.loads(Path('build/ike_p2c2/compare.json').read_text())['claims']
for i, v in raw.items():
    c = by[i]; hist(c, 'reviewed', f"2차 비교 검토 판정 {v['verdict']}({c['wording_rev']}번째 문장)", '2차 비교 검토 세션', 'none')
    c['review'].update(state='reviewed', wording_rev=c['wording_rev'], verdict=v['verdict'], ref='docs/ike/piano/review.json#second_review.comparison')
ME = '2차 검토 조정 세션'
def fix(i, reason, add, statement=None, **k):
    c = by[i]; c['evidence'] += add
    if add: hist(c, 'evidence_added', reason, ME, 'new_evidence')
    if statement:
        hist(c, 'restated', reason, ME, 'error_found', previous_statement=c['statement']); c['statement'] = statement; c['wording_rev'] += 1
    c.update(k)
S = d['default_subject']
fix('PNO-I-010', '2차 비교 검토: 페달로 댐퍼를 들어 둔 경우가 빠져 PNO-I-016과 부딪친다',
    [ev('SRC-YAM-SELECTION1', 'Dampers remain lifted even if the fingers are taken off the keys, sustaining all played notes.', 'partial', '페달을 밟은 경우의 예외를 말함')],
    '댐퍼가 있는 음은 건반을 누르면 댐퍼가 줄에서 들리고, 페달로 댐퍼를 들어 두지 않았다면 건반을 놓을 때 내려와 소리를 멈춘다. 맨 위쪽 음에는 댐퍼가 없을 수 있다.',
    scope=S + '. 어느 음까지 댐퍼가 있는지는 악기마다 다르다', approved_value='댐퍼가 있는 음은 페달을 쓰지 않으면 건반을 놓을 때 멈춤',
    conditions=['페달로 댐퍼를 들어 두지 않은 경우다'] + by['PNO-I-010']['conditions'])
fix('PNO-I-012', '2차 비교 검토: 넷째 줄을 더한 블뤼트너 악기의 예외가 빠졌다',
    [ev('SRC-WIKI-PIANO', 'except the Blüthner Aliquot stringing, which uses an additional fourth string in the upper two treble sections.', 'partial', '예외를 말함. 원문 다음 문장은 이 줄을 해머가 치지 않는다고 한다')],
    '보통 음 하나에 줄이 하나에서 셋까지 있다. 가장 낮은 음들은 한 줄, 그 위는 두 줄, 가운데와 높은 음은 세 줄이다. 바뀌는 자리는 설계마다 다르다.',
    conditions=['보통의 경우다. 블뤼트너 알리쿼트 방식은 높은 음역에 해머가 치지 않는 넷째 줄을 더한다'],
    counter_search='찾은 말: four strings per/for each, fourth string / 범위: 앞의 말은 1차 때 받은 본문 152개, 뒤의 말은 공통 데이터의 본문 31개 / 결과: 2곳. Euphonics의 해머 계산에서 해머 덜시머류의 줄 묶음을 2·3·4개로 말한 문장, 그리고 블뤼트너 알리쿼트의 넷째 줄(백과). 뒤의 것은 예외로 조건에 적었다')
fix('PNO-I-021', '2차 비교 검토: 그랜드처럼 작동하는 업라이트가 조금 있다는 예외가 빠졌다',
    [ev('SRC-FPP-II24', 'There are a few upscale uprights in which the soft pedal works similarly to that of the grands.', 'partial', '예외를 말함'),
     ev('SRC-EU-7-3', 'the difference of loudness with and without this pedal is not very great.', 'partial', '우나 코르다를 말함. 크기 차이가 크지 않다는 자료')],
    '왼쪽(소프트) 페달은 보통 소리를 여리게 하는 데 쓴다. 작동 방식은 대개 그랜드와 업라이트가 다르고, 그랜드에서는 음색도 바뀐다.',
    conditions=['그랜드와 비슷하게 작동하는 고급 업라이트가 조금 있다'])
by['PNO-I-021']['conflicts'].append(dict(value='페달을 밟을 때와 밟지 않을 때의 크기 차이가 그리 크지 않다', source='SRC-EU-7-3', reason='Euphonics의 우나 코르다 설명. 문장에서 얼마나 여려지는지를 말하지 않는다', resolved=True))
c = by['PNO-I-014']; e = next(x for x in c['evidence'] if x['source_id'] == 'SRC-EU-7-3')
e.update(supports='partial', note='피아노가 아니라 12현 기타의 둘째 코스를 본뜬 계산 모형. 이중 감쇠라는 말의 뜻만 받친다')
eu = V.norm((T / 'eu_11_2.txt').read_text()); a = eu.find('Two other effects have already'); b = eu.find('to the sound of a piano.', a) + len('to the sound of a piano.')
fix('PNO-I-014', '2차 비교 검토의 주석: Euphonics 7.3의 그래프는 기타 줄의 모형이다. 피아노를 말하는 문장을 근거로 더했다',
    [ev('SRC-EU-11-2', eu[a:b], 'yes', '피아노의 이중 감쇠를 말함')], notes='Euphonics 7.3의 그래프는 12현 기타를 본뜬 계산 모형이다. 피아노의 근거로는 11.2를 쓴다')
d['revision'] = 3; d['revision_history'].append(dict(revision=3, date='2026-12-24', what='2차 비교 검토 반영. 문장 셋과 근거 하나를 고침. 승인·보류 판정은 그대로'))
F.write_text(json.dumps(d, ensure_ascii=False, indent=1))
IDS = {'PNO-I-010', 'PNO-I-012', 'PNO-I-014', 'PNO-I-021'}
p = ike_packet.packet({**d, 'revision': '-'}, T, IDS, 260, 'texts', {e['source_id'] for i in IDS for e in by[i]['evidence']}).replace(' (판 -)', '')
o = Path('build/ike_p2c2/reread_in'); shutil.rmtree(o, ignore_errors=True); o.mkdir(); (o / 'packet.md').write_text(p); print(len(p))
