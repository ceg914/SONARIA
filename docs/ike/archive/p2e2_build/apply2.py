"""첫 재검토를 반영한다. 악기 주장의 문장은 바뀌지 않는다. 음원 규칙 다섯을 좁히고, 묶음이 잘못 보여 준 Stevens의 트롬본 절을 원문째 싣는다."""
import json, sys
from pathlib import Path
sys.path.insert(0, 'docs/ike/tools'); sys.path.insert(0, 'docs/ike/archive/p2e2_build'); import lib
D = '2026-12-25'; raw = json.loads(Path('build/ike_brass2/reread.json').read_text()); OUT = Path('build/ike_sessions_e2/p2e2_re2_in'); OUT.mkdir(parents=True, exist_ok=True); pk = []
for i, ids in (('trombone', ('TBP-R-01', 'TBP-R-02', 'TBP-R-06')), ('tuba', ('TUP-R-01', 'TUP-R-05'))):
    f = Path(f'docs/ike/{i}/composition_rules.json'); r = json.loads(f.read_text()); pc = {c['id']: c for c in json.loads(Path(f'docs/ike/{i}/patch/patch_claims.json').read_text())['claims']}
    for x in r['patch_rules']['rules']:
        if x['id'] in ids:
            v = raw['rules'][x['id']]; assert v['verdict'] == 'weaken' and len(x['history']) == 1; x['history'].append(dict(date=D, reason='재검토: '+v['problem'], previous={'rule': x['rule']})); x['rule'] = v['proposed_rule']
            if x['id'] == 'TBP-R-02': x['ai_action'] = '악보에는 글리산도를 남긴다. 소리는 확인되지 않았다고 알린다'
            pk.append(f"{x['id']}: {x['rule']} | 할 일: {x['ai_action']} | 근거: "+' / '.join(f"{c} {pc[c]['statement']} (한계: {pc[c]['limits']})" for c in x['claims']))
    f.write_text(json.dumps(r, ensure_ascii=False, indent=1))
c = next(c for c in json.load(open('docs/ike/trombone/research.json'))['claims'] if c['id'] == 'TBN-I-030'); t = lib.TXT['st_10']; a = t.find('Trills & Tremolos 1. Since there are no valves or pistons on a trombone'); b = t.find('Tuba (Adler CD 3, tuba.mov)'); e = next(e for e in c['evidence'] if e['source_id'] == 'SRC-ST-10'); q = int(''.join(z for z in e['locator'] if z.isdigit())); assert 0 < a < q < b
M = {n: json.load(open(f'build/ike_brass2/patch/{n}.json'))['render_checks'] for n in ('tb_sus', 'tb_vib', 'tu_sus')}
(OUT/'packet.md').write_text(f"# 악기 주장\nTBN-I-030 [T2, {c['nature']}, {c['verdict']}] {c['statement']} | 범위: {c['scope']} | 값: {c['approved_value']}\n근거 1 Philharmonia(hug_trombone_effects): {c['evidence'][0]['excerpt']}\n근거 2 Stevens(st_10, 비백과): {e['excerpt']}\n앞 재검토는 근거 2가 트럼펫 절의 문장으로 보여 보류했다. 같은 문장이 여러 악기 절에 되풀이되기 때문이다. 아래는 st_10의 트롬본 절 가운데 트릴부터 튜바 머리 직전까지의 원문이다.\n---\n{t[a:b]}\n---\n\n# 음원 규칙\n" + '\n'.join(pk) + '\n\n# 측정값\n' + json.dumps({n: dict(ends={k: [v['last_sound_s'], v['max_sustain_s']] for k, v in m['PE-07']['by_keyswitch']['None']['keys'].items()}, layer_step_db={k: v['layer_step_db'] for k, v in m['PE-04']['by_keyswitch']['None']['keys'].items()}, neighbour_vel100=m['PE-09']['by_keyswitch']['None']['over_4db']) for n, m in M.items()}) + '\nends는 [마지막 소리(초), 봉우리보다 40 dB 작아진 때(초)]다.\n'); print((OUT/'packet.md').stat().st_size)
