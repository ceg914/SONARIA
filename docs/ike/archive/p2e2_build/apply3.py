"""둘째 재검토가 고치라고 한 음원 규칙 둘. 재검토 한도를 다 써서 준 문장을 그대로 옮기고 숫자는 시험으로 확인한다."""
import json
from pathlib import Path
raw = json.loads(Path('build/ike_brass2/reread2.json').read_text())['rules']; f = Path('docs/ike/trombone/composition_rules.json'); r = json.loads(f.read_text())
for x in r['patch_rules']['rules']:
    if x['id'] in ('TBP-R-02', 'TBP-R-06'):
        assert len(x['history']) == 2; p = raw[x['id']]; x['history'].append(dict(date='2026-12-25', reason='둘째 재검토: '+p['problem'], previous={'rule': x['rule'], 'ai_action': x['ai_action']})); x['rule'], _, a = p['proposed_rule'].partition(' 할 일: '); x['ai_action'] = a or '악보에는 글리산도를 남긴다. 소리는 확인되지 않았다고 알린다'
f.write_text(json.dumps(r, ensure_ascii=False, indent=1))
