"""비교 검토를 반영한다(research 2판, 규칙, 음원 주장). 바뀐 것만 담은 재검토 묶음을 만든다. 한 번만 돌린다. claims.py·rules.py를 다시 돌리면 1판으로 돌아간다."""
import json, sys
from pathlib import Path
sys.path.insert(0, 'docs/ike/tools'); import ike_packet; import ike_validate as V
B = 'docs/ike/timpani/'; F, RF, PF = Path(B+'research.json'), Path(B+'composition_rules.json'), Path(B+'patch/patch_claims.json'); T = Path('build/ike_timpani/txt')
d, rl, pc = (json.loads(f.read_text()) for f in (F, RF, PF)); assert d['revision'] == 1
raw = json.loads(Path('build/ike_timpani/compare.json').read_text()); by = {c['id']: c for c in d['claims']}; ME = '본 조사 세션'; D = '2026-12-24'; REF = 'docs/ike/timpani/review.json#comparison'
def hist(c, typ, reason, who=ME, cause='none', **k): c['history'].append({'date': D, 'type': typ, 'from': c['verdict'], 'to': c['verdict'], 'reason': reason, 'by': who, 'criteria_version': 'v4', 'cause': cause, **k})
for i, v in raw['claims'].items():
    c = by[i]; hist(c, 'reviewed', f"비교 검토 판정 {v['verdict']}(1번째 문장)", '비교 검토 세션'); c['review'].update(state='reviewed', wording_rev=1, verdict=v['verdict'], ref=REF)
def restate(i, st, scope, reason, value=None):
    c = by[i]; old = dict(statement=c['statement'], scope=c['scope'], value=c['approved_value']); c['statement'], c['scope'] = st, scope; c['wording_rev'] += 1
    if value: c['approved_value'] = value
    c['review'].update(state='unreviewed'); hist(c, 'restated', reason, previous_statement=old['statement'] if 'statement' in old else c['statement'], previous=old)
a = raw['claims']
restate('TMP-I-013', a['TMP-I-013']['proposed_statement'], a['TMP-I-013']['proposed_scope'], "비교 검토: '다른 북보다'는 근거보다 넓다. Yamaha가 견준 것은 보통의 북이다")
restate('TMP-I-014', a['TMP-I-014']['proposed_statement'], a['TMP-I-014']['proposed_scope'], '비교 검토: 이 진동을 음높이로 듣는다고 단정할 근거가 없다', '지름 마디가 하나인 진동을 1로 놓으면 약 1.5와 약 2')
txt = V.norm((T/'st_13.txt').read_text()); tail = 'Although 2 mallets are most common, 4 mallets can be requested for multiple notes and chords Note that the player will always have to execute the two mallets on adjacent drums.'
q33 = '"Rolls" or Extremely fast unison repeated notes similar to bowed tremolos are quite effective g. ' + tail
for i, q in (('TMP-I-006', tail), ('TMP-I-033', q33)):
    p = txt.find(V.norm(q)); assert p > 0, i; e = next(x for x in by[i]['evidence'] if x['source_id'] == 'SRC-ST-13')
    e.update(excerpt=q, locator=f'본문 {p}번째 글자부터', note='팀파니 절'); hist(by[i], 'evidence_added', '비교 검토: 인용 위치가 실로폰 절이었다. 같은 문장이 있는 팀파니 절로 바로잡음. 문장은 그대로')
VAL = {'001': '북 한 대의 값: 완전5도쯤~한 옥타브쯤. 크기 하나의 폭을 이 값으로 정하지 않는다', '003': '북끼리 견줄 때 클수록 낮음', '023': '세트의 북 수: 2~5대(흔한 구성이고 한계가 아님)', '024': '세트의 놓는 방식: 두 가지(관습)', '025': '세트의 북마다 음을 배정해 본다(권고)'}
for k, v in VAL.items(): c = by['TMP-I-'+k]; hist(c, 'reviewed', '값의 표기를 고침. 비교 검토: 값만 읽으면 한 대인지 세트인지, 한계인지 관습인지 알 수 없다. 문장은 그대로', previous=dict(value=c['approved_value'])); c['approved_value'] = v
NOTE = {'024': '이 구분은 엄격하지 않고 북미 연주자도 독일식을 많이 쓴다(백과)', '030': '테두리에 바짝 붙여 치면 얇고 빈 소리가 난다(백과)', '031': '맞춰진 진동이 약하다는 말은 Euphonics, 이어지는 저음이 없다는 말은 Yamaha에 있다. 둘을 이은 것은 조사 세션이다', '032': '백과가 꺼린다고 한 것은 크게 치거나 단단한 채로 칠 때다', '039': '길이를 정확히 적으라는 권고는 Stevens 하나의 말이다', '002': "Stevens의 'C3 = Middle C'는 이디오폰 절의 말이고 팀파니 절에는 따로 없다. 백과의 33인치 C2와는 맞는다. 피콜로를 표에서는 21인치, 본문에서는 27인치라고 적어 스스로 어긋난다"}
for k, v in NOTE.items(): c = by['TMP-I-'+k]; c['notes'] = '. '.join(x for x in (c.get('notes'), v) if x); hist(c, 'reviewed', '비교 검토의 메모를 옮김. 문장은 그대로')
d['revision'] = 2; d['revision_history'].append(dict(revision=2, date=D, what='비교 검토 반영. TMP-I-013·014의 문장을 고치고, 006·033의 인용 위치를 바로잡고, 001·003·023·024·025의 값에 한 대/세트와 관습 표시를 붙임'))
F.write_text(json.dumps(d, ensure_ascii=False, indent=1))
R = {r['id']: r for r in rl['rules'] + rl['patch_rules']['rules']}
def rule(i, new, why, **k): R[i]['history'] = [dict(date=D, reason=why, previous={'rule': R[i]['rule'], **{x: R[i][x] for x in k}})]; R[i].update(rule=new, **k)
r = raw['rules']
rule('TMP-R-02', r['TMP-R-02']['proposed_rule'], r['TMP-R-02']['problem'])
rule('TMP-R-03', '한 대로 다른 음을 내려면 페달로 다시 조율해야 한다. 다시 조율하는 자리와 횟수를 표시만 하고, 쉴 틈이 있는지는 사용자가 정하게 한다.', r['TMP-R-03']['problem'], enforcement='advisory', nature='musical', modes={**R['TMP-R-03']['modes'], 'realistic': '표시만 한다'})
rule('TPE-R-03', 'VSCO의 단타와 롤은 같은 건반에서 가까운 봉우리의 자리가 다르다. 41~43번은 93~95센트, 48~50번은 113~114센트, 44~47번은 26~28센트, 51~52번은 14센트 차이다. 53~57번은 견줄 수 없다. 음높이는 판정하지 못했으므로 어느 쪽이 맞게 들리는지는 듣기 전에는 모른다.', r['TPE-R-03']['problem'])
rule('TPE-R-05', r['TPE-R-05']['proposed_rule'], r['TPE-R-05']['problem'], ai_action='말렛을 바꾸라는 지시가 소리에 반영되는지 확인되지 않았다고 알린다')
rl['defaults']['techniques'] = '배포 데이터의 application.techniques에서 미확인은 "이 음원에서 되는지 확인되지 않음"이다. 악기에서 확인된 연주법(치는 자리, 롤, 글리산도, 댐핑 등)은 layers.performance에 있다. 악기에서도 미확인인 것은 unconfirmed 목록을 따른다'
rl['defaults']['physical_limits'] = 'application.physical_limits에는 관습과 권고(북의 수, 놓는 방식, 음 배정)도 들어 있다. 이름과 달리 막는 근거로 쓰지 않는다'
RF.write_text(json.dumps(rl, ensure_ascii=False, indent=1))
P = {c['id']: c for c in pc['claims']}
for i in ('TMP-P-001', 'TMP-E-001', 'TMP-E-004'):
    v = raw['patch'][i]; P[i]['history'] = [dict(date=D, reason='비교 검토: '+v['problem'], previous=P[i]['statement'])]; P[i]['statement'] = v['proposed_statement']
pc['claims'].append(dict(id='TMP-E-012', layer='engine', statement='VSCO 단타로 열 가지 내보내기 조건(CPU 부하, 8트랙과 stem, 동시에 3개 등)에서 178번 내보냈다. 기준 파일과 다른 것도, 끝났다고 했는데 틀린 것도 0번이다.', measured_in=['vsco_hit_export.json'], limits='이 리눅스 컨테이너의 값이다. Windows 실제 PC에서는 재지 않았다'))
P = {c['id']: c for c in pc['claims']}; PF.write_text(json.dumps(pc, ensure_ascii=False, indent=1))
IDS = {'TMP-I-'+k for k in ('013', '014', '006', '033', *VAL)}
p = ike_packet.packet({**d, 'revision': '-'}, T, IDS, 220, 'texts', {e['source_id'] for i in IDS for e in by[i]['evidence']}).replace(' (판 -)', '')
hyp, eu = (V.norm((T/f).read_text()) for f in ('hyp_timpani.txt', 'eu_3_6_tuned_drums.txt')); cut = lambda t, q: t[max(0, t.find(q)-350):t.find(q)+350]
p += '\n\n# TMP-I-014의 다른 문맥\n' + '\n'.join(f'⟦{x}⟧' for x in (cut(hyp, 'missing fundamental effect might'), cut(eu, 'missing fundamental')))
p += '\n\n# 배포되는 값\n' + '\n'.join(f"{i}: {by[i]['approved_value']}" for i in sorted(IDS))
CR = ('TMP-R-02', 'TMP-R-03', 'TPE-R-03', 'TPE-R-05'); need = sorted({x for i in CR for x in R[i]['claims'] if x in by} | {'TMP-I-008', 'TMP-I-018'})
p += '\n\n# 고친 규칙\n' + '\n'.join(f"{i} [{R[i]['enforcement']}, {R[i]['nature']}]: {R[i]['rule']} | 할 일: {R[i]['ai_action']} | 현실 모드: {R[i]['modes']['realistic']} | 근거: {R[i]['claims']} | 메모: {R[i]['note']}" for i in CR) + '\n\n규칙의 근거 주장\n' + '\n'.join(f"{i} [{by[i]['verdict']}] {by[i]['scope']} | {by[i]['statement']}" for i in need) + '\n' + '\n'.join(f"{i} {P[i]['statement']} | 한계: {P[i]['limits']}" for i in ('TMP-P-004', 'TMP-E-002'))
hit, rol = (json.load(open(B+f'patch/tp_vsco_{n}.json'))['tests'] for n in ('hit', 'roll')); ex = json.load(open(B+'patch/vsco_hit_export.json'))['engines']['vsco_timpani']['patches']['Timpani.sfz']['cases']; pf = [json.load(open(B+f'patch/vsco_{n}_pf_pe.json')) for n in ('hit', 'roll')]
m = dict(단타_롤_가까운_봉우리_센트={k: [t['TP-01']['keys'][k]['nearest_peak_cents'] for t in (hit, rol)] for k in hit['TP-01']['keys']}, TP03={'단타': hit['TP-03'], '롤': rol['TP-03'], '재는 방법': '건반을 뗀 뒤 0.5~1.0초의 크기를 같은 때 누르고 있는 소리와 견줌'}, PE05=[x['render_checks']['PE-05'] for x in pf], 샘플_기준건반=[42, 46, 49, 52, 54], 내보내기={k: {x: v[x] for x in ('exports', 'status', 'different_from_truth', 'reported_done_but_wrong')} for k, v in ex.items()})
p += '\n\n# 고친 음원 주장(claims에 넣어 답한다)\n' + '\n'.join(f"{i}: {P[i]['statement']} | 한계: {P[i]['limits']}" for i in ('TMP-P-001', 'TMP-E-001', 'TMP-E-004', 'TMP-E-012')) + '\n측정값: ' + json.dumps(m, ensure_ascii=False)
o = Path('build/ike_sessions/p2d_re_in'); o.mkdir(parents=True, exist_ok=True); (o/'packet.md').write_text(p); print(len(p), sum(v['exports'] for v in ex.values()))
