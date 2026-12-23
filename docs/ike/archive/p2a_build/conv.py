import sys,re,hashlib
from pathlib import Path
sys.path.insert(0,'docs/ike/tools')
from ike_fetch import html_to_text
from ike_validate import norm
H=Path('build/ike_p2a/html'); T=Path('build/ike_cache/txt'); seen={}
for f in sorted(H.glob('*.html')):
    if f.stat().st_size<500 or f.stem in('berk','octa','mymt','vsl','tor_root','unsw2','unsw_vindex','hug_root'): continue
    t=html_to_text(f.read_text(encoding='utf-8',errors='replace'))
    if f.stem.startswith('wiki_'):
        m=re.search(r'\n\s*(References|Notes|Footnotes|Citations|Sources)\s*(\[ ?edit ?\])?\s*\n',t); 
        if m and m.start()>1500: t=t[:m.start()]
    h=hashlib.sha256(norm(t).encode()).hexdigest()
    dup=seen.get(h); seen.setdefault(h,f.stem)
    c=lambda w: len(re.findall(w,t,re.I))
    print(f"{f.stem:28} {len(t):7} viol {c('violin'):4} bow {c(r'bow'):4} string {c('string'):4} fing {c('finger'):3} {'= '+dup if dup else ''}")
    if not dup: (T/f"vn_{re.sub(r'[^A-Za-z0-9_-]','_',f.stem)}.txt").write_text(t,encoding='utf-8')
