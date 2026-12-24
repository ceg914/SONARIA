import json,shutil
from pathlib import Path
import ike_box
out=Path('build/ike_sessions/p2b_re_in'); shutil.rmtree(out,ignore_errors=True); out.mkdir(parents=True); ch=json.load(open('build/ike_p2b/changed.json')); s=''
for i,rl in(('viola',{'VLA-R-03','VLA-R-05'}),('cello',{'VCL-R-03','VCL-R-05'})):
    d=json.load(open(f'docs/ike/{i}/research.json')); ike_box.TEXTS=Path(f'build/ike_bowed/{"vt" if i=="viola" else "ct"}')
    ike_box.build(d,out/i,set(ch[i]),(),{'rules':[r for r in json.load(open(f'docs/ike/{i}/composition_rules.json'))['rules'] if r['id'] in rl]},'',200)
    s+=(out/i/'packet.md').read_text()+'\n\n'; shutil.rmtree(out/i)
(out/'packet.md').write_text(s); print(len(s))
