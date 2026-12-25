"""둘째 재검토를 반영한다(호른 research 4판). 재검토 두 번을 다 써서, 지금 문장에 agree를 받지 못한 악기 주장은 보류로 내리고 그것에 기댄 규칙은 뺀다. 음원 쪽은 검토가 준 좁은 문장을 그대로 옮기고 숫자는 시험으로 확인한다."""
import json
from pathlib import Path
D = '2026-12-25'; rr = json.loads(Path('build/ike_brass/reread2.json').read_text()); dump = lambda o, f: Path(f).write_text(json.dumps(o, ensure_ascii=False, indent=1))
for inst in ('trumpet', 'horn'):
    B = f'docs/ike/{inst}/'; d = json.loads(Path(B+'research.json').read_text()); assert d['revision'] == 3
    for c in d['claims']:
        v = rr['claims'].get(c['id'])
        if v:
            c['history'].append({'date': D, 'type': 'reviewed', 'from': c['verdict'], 'to': c['verdict'], 'reason': f"둘째 재검토 판정 {v['verdict']}({c['wording_rev']}번째 문장)", 'by': '재검토 세션 2', 'criteria_version': 'v4', 'cause': 'none'})
            c['review'].update(state='reviewed', wording_rev=c['wording_rev'], verdict='cannot_verify' if v['verdict'] == 'hold' else v['verdict'], ref=B+'review.json#reread')
        if c['id'] in ('HRN-I-020', 'HRN-I-028'):
            old, c['verdict'] = c['verdict'], 'held'; prev = c['approved_value']; c['approved_value'] = None
            c.update(hold_reason='not_reviewed', needed='재검토를 두 번 했고 지금 문장과 조건에 agree를 받지 못했다. 다음 개정에서 이 제안으로 고쳐 다시 검토한다: ' + v['proposed_statement'])
            c['history'].append({'date': D, 'type': 'reviewed', 'from': old, 'to': 'held', 'reason': '둘째 재검토: '+v['problem'], 'by': '본 조사 세션', 'criteria_version': 'v4', 'cause': 'none', 'previous': {'approved_value': prev}})
            for m in d['capability_matrix']:
                if m['instrument_claim'] == c['id']: m['instrument'] = 'unknown'
    if inst == 'horn':
        d['revision'] = 4; d['revision_history'].append(dict(revision=4, date=D, what='둘째 재검토 반영. HRN-I-020, HRN-I-028을 보류로 내림. 문장은 그대로'))
        r, p = (json.loads(Path(B+f).read_text()) for f in ('composition_rules.json', 'patch/patch_claims.json'))
        x = next(q for q in r['rules'] if q['id'] == 'HRN-R-10'); r['rules'].remove(x)
        r['unconfirmed'].append(dict(topic='핸드 스토핑의 기보와 운지(전 HRN-R-10)', enforcement='none', why='근거 주장 HRN-I-028이 둘째 재검토 뒤 보류다. 올라가는 폭이 F관과 B♭관에서 다르다는 자료가 있다', claims=['HRN-I-028'], if_user_asks='막은 음의 표시(+, o)와 폭은 아직 승인되지 않았다고 답하고 AI가 음을 옮기지 않는다'))
        y = next(q for q in r['patch_rules']['rules'] if q['id'] == 'HRE-R-04'); y['history'].append(dict(date=D, reason='둘째 재검토: '+rr['rules']['HRE-R-04']['problem'], previous={'rule': y['rule']})); y['rule'] = rr['rules']['HRE-R-04']['proposed_rule'].split(' | ')[0]
        e = next(q for q in p['claims'] if q['id'] == 'HRN-E-001'); e['history'].append(dict(date=D, reason='둘째 재검토: '+rr['claims']['HRN-E-001']['problem'], previous={k: e[k] for k in ('statement', 'limits')})); e['statement'] = rr['claims']['HRN-E-001']['proposed_statement']
        dump(r, B+'composition_rules.json'); dump(p, B+'patch/patch_claims.json')
        for q in r['rules']: assert not {'HRN-I-020', 'HRN-I-028'} & set(q['claims']), q['id']
    dump(d, B+'research.json')
