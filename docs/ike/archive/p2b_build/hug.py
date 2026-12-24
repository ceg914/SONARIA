import subprocess,re,time
from pathlib import Path
O=Path('build/ike_bowed'); B='https://andrewhugill.com/OrchestraManual/'
def get(u,k):
    f=O/'html'/f'{k}.html'; c=subprocess.run(['curl','-sL','--max-time','40','-o',str(f),'-w','%{http_code}',u],capture_output=True,text=True).stdout; time.sleep(2)
    if c=='200': subprocess.run(['python3','docs/ike/tools/ike_fetch.py','--convert',str(f),str(O/'txt'/f'{k}.txt')])
    else: f.unlink(missing_ok=True)
    return c
for i,p in (('viola','va'),('cello','vc')):
    print(p,get(B+i+'s.html',f'{p}_hug_s')); h=(O/'html'/f'{p}_hug_s.html').read_text(errors='replace')
    L=sorted({x for x in re.findall(r'href="([^"#]+\.html)"',h) if i in x.lower()}); print(L)
    for x in L:
        if x!=i+'s.html': k=f'{p}_hug_'+re.sub(r'.*_','',x[:-5]); print(k,get(B+x,k),(O/'txt'/f'{k}.txt').stat().st_size if (O/'txt'/f'{k}.txt').exists() else 0)
    for n in ('index','lefthand'): k=f'{p}_hugm_{n}'; print(k,get(f'https://andrewhugill.com/manuals/{i}/{n}.html',k))
