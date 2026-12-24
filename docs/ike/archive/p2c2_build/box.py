"""공통 주장 2차 검토의 묶음을 만든다. 저장소 맨 위에서 돌린다. 본문은 build/ike_p2c2/txt에 있어야 한다."""
import json, shutil, sys
from pathlib import Path
sys.path.insert(0, 'docs/ike/tools'); import ike_box
T = Path('build/ike_p2c2/txt'); ike_box.TEXTS = T; out = Path('build/ike_p2c2/in')
d = json.load(open('docs/ike/piano/research.json')); d['revision'] = '-'
only = {c['id'] for c in d['claims'] if c['verdict'] in ('approved', 'conditional')}
held = '\n\n# 보류 주장(한 줄씩)\n' + '\n'.join(f"{c['id']} [{c['nature']}] {c['statement']} — {c['hold_reason']} | 가진 근거: {', '.join(e['source_id'] for e in c['evidence'])}" for c in d['claims'] if c['id'] not in only)
A = json.load(open('docs/ike/piano/blind.json'))['answers']
A = A.items() if isinstance(A, dict) else [(a.get('question') or a.get('question_id') or a.get('q'), a) for a in A]
blind = '\n\n# 블라인드 답\n' + '\n'.join(f"{k}: {str(a.get('answer') or a.get('value'))[:260]}" for k, a in A)
r = ike_box.build(d, out, only, extra=held + blind, n=110)
for s in d['sources']:
    shutil.copy(T / f"{s['cache_stem']}.txt", out / 'texts')
p = (out / 'packet.md').read_text().replace(' (판 -)', ''); (out / 'packet.md').write_text(p)
print(len(only), len(p), len(list((out / 'texts').iterdir())))
for w in ('history', 'review.json', 'restated', 'reread', '재검토', '비교 검토', '수정 비율', '38.1', '상한', '30%', 'agree', 'wording_rev', '2판', '1판', '검토'):
    for l in p.split('\n'):
        if w in l: print('확인', w, '|', l[:160])
