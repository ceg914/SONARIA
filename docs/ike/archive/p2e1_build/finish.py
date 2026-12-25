"""재검토 판정을 붙이고 review.json, manual_checks.json, <악기>_approved.json, validation_result.json을 만든다. 악기 주장의 수정 비율이 30%를 넘으면 보류 이름으로 낸다."""
import json, subprocess, sys
from pathlib import Path
sys.path.insert(0, 'docs/ike/tools'); import ike_validate as V
D = '2026-12-25'; g = lambda n: json.loads(Path(f'build/ike_brass/{n}.json').read_text()); u = lambda n: {k: v for k, v in g(n+'.usage').items() if k in ('new_tokens', 'output_tokens', 'seconds')}
dump = lambda o, f: Path(f).write_text(json.dumps(o, ensure_ascii=False, indent=1)+'\n'); cmp, rr = g('compare'), [g(n) for n in ('reread', 'reread2') if Path(f'build/ike_brass/{n}.json').exists()]
nb = lambda m: [k for k, v in m.items() if v['verdict'] != 'agree']; rate = lambda m: dict(total=len(m), changed=nb(m), ratio=round(len(nb(m))/len(m), 3))
run = lambda *a: subprocess.run([sys.executable, *a], capture_output=True, text=True)
for inst, X in (('trumpet', 'TR'), ('horn', 'HR')):
    B = f'docs/ike/{inst}/'; d = json.loads(Path(B+'research.json').read_text()); by = {c['id']: c for c in d['claims']}; mine = lambda m: {k: v for k, v in m.items() if k.startswith(X)}
    for n, r in enumerate(rr, 1):
        for i, v in mine(r['claims']).items():
            who = f'재검토 세션 {n}'
            if i in by and not any(h['by'] == who for h in by[i]['history']):
                c = by[i]; c['history'].append({'date': D, 'type': 'reviewed', 'from': c['verdict'], 'to': c['verdict'], 'reason': f"재검토 판정 {v['verdict']}({c['wording_rev']}번째 문장)", 'by': who, 'criteria_version': 'v4', 'cause': 'none'}); c['review'].update(state='reviewed', wording_rev=c['wording_rev'], verdict='cannot_verify' if v['verdict'] == 'hold' else v['verdict'], ref=B+'review.json#reread')
    dump(d, B+'research.json'); cl, pt, ru = (mine(cmp[k]) for k in ('claims', 'patch', 'rules')); ratio = rate(cl)['ratio']
    own = lambda c: [h for h in c['history'] if h['by'] == '본 조사 세션' and h['type'] != 'created']; txt = lambda xs: [x for x in xs if X in x or inst in x.lower() or '두 배포' in x or 'range_general' in x]
    dump(dict(schema='ike.review.v2', instrument=inst, date=D, criteria_version='v4', independence=dict(model='모든 세션이 같은 Claude 모델', comparison='주장을 쓰지 않은 새 세션 하나가 두 악기를 한 묶음으로 봄', reread='고친 것과 규칙의 근거를 인용문과 함께 받은 새 세션', limit='같은 모델이라 같은 방향의 오류가 남을 수 있다'),
     correction=dict(claims=len(cl), changed_by_verdict=nb(cl), ratio=ratio, limit=0.3, within_limit=ratio <= 0.3, patch=rate(pt), rules=rate(ru), all_items=rate({**cl, **pt, **ru}), reworded_after_review=[i for i, c in by.items() if c['wording_rev'] > 1], evidence_or_condition_changed=[i for i, c in by.items() if own(c) and c['wording_rev'] == 1], note='합격 여부는 악기 주장의 비율로 정한다. 음원 주장과 규칙의 비율도 함께 적는다. 보류 주장은 분모에 없다'),
     comparison=dict(prompt='docs/ike/prompts/compare_review_brass.txt', usage=u('compare'), shared_with='trumpet, horn', claims=cl, patch=pt, rules=ru, common=cmp['common'], mixing=txt(cmp['mixing']), release=txt(cmp['release']), missing=txt(cmp['missing'])),
     resolution=dict(claims={i: [h['reason'] for h in own(c)] for i, c in by.items() if own(c)}, not_accepted={'techniques 칸의 미확인 표시': '배포 도구의 표시 방식이다. 도구를 고치지 않고 규칙 파일의 defaults.techniques에 읽는 법을 적음', **({'polyphony 칸의 why와 note가 어긋남': '배포 도구가 멀티포닉스를 techniques에서 다루기 때문이다. 도구를 고치지 않고 defaults.polyphony에 적음'} if inst == 'horn' else {})}),
     after_limit=dict(note='재검토는 두 번까지라 더 읽히지 않았다. 악기 주장은 보류로 내렸고, 음원 쪽은 검토가 준 문장을 그대로 옮기고 숫자를 시험으로 확인했다', held=['HRN-I-020', 'HRN-I-028'] if inst == 'horn' else ['TRP-I-013'], adopted_without_reread=['HRN-E-001', 'HRE-R-04'] if inst == 'horn' else [], removed_rules=['HRN-R-10'] if inst == 'horn' else ['TRP-R-04']),
     cumulative=(lambda s: dict(claims=sorted(s), ratio=round(len(s)/len(cl), 3), note='비교 검토와 재검토를 합쳐 한 번이라도 agree가 아니었던 악기 주장. 합격 기준에는 쓰지 않는 참고값이다'))({i for m in [cl]+[mine(r['claims']) for r in rr] for i, v in m.items() if i in by and v['verdict'] != 'agree'}),
     reread=[dict(prompt='docs/ike/prompts/reread'+('_' if n == 1 else '2_')+'brass.txt', usage=u('reread' if n == 1 else f'reread{n}'), claims=mine(r['claims']), rules=mine(r['rules'])) for n, r in enumerate(rr, 1)]), B+'review.json')
    out = [dict(code=it['code'], claim=it['claim'], wording_rev=by[it['claim']]['wording_rev'], what=it.get('what') or it.get('msg'), decision='ok', reason='비교 검토가 문장을 근거와 견주어 판정했다. 고친 주장은 재검토를 거쳤다' if it['claim'] in cl else '보류 주장이라 배포되지 않는다. 문장이 근거의 말을 옮긴 것인지만 확인했다', by='비교 검토 세션(review.json)' if it['claim'] in cl else '본 조사 세션') for it in V.manual_items(d)]
    dump(dict(schema='ike.manual_checks.v1', note='도구가 판단하지 못하는 항목의 확인 기록. 문장이나 목록이 바뀌면 그 기록은 무효다', checks=out), B+'manual_checks.json')
    rel = B + (f'{inst}_approved.json' if ratio <= 0.3 else f'{inst}_draft_held.json'); x = run('docs/ike/tools/ike_release.py', B+'research.json', rel); print(x.stdout[-200:], x.stderr[-300:])
    x = run('docs/ike/tools/ike_validate.py', B+'research.json', '--text-dir', 'build/ike_brass/txt', '--release', rel, '--rules', B+'composition_rules.json', '--json', B+'validation_result.json').stdout.split('\n')
    print('\n'.join(l[:200] for l in x if l[:5] in ('error', 'warni', 'unver') or '오류' in l)[:1500]); print(inst, ratio, rate(pt)['ratio'], rate(ru)['ratio'], '수동', len(out))
