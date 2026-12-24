import subprocess,concurrent.futures as F,re,json
from pathlib import Path
O=Path('build/ike_bowed'); U={}
TOR='https://timbreandorchestration.org/isfee/extreme-orchestration/bowed-strings/instruments/'
for i,p in (('viola','va'),('cello','vc')):
    U[f'{p}_tor']=TOR+i; U[f'{p}_phil']=f'https://philharmonia.co.uk/resources/instruments/{i}/'
    U[f'{p}_wiki']='https://en.wikipedia.org/wiki/'+i.capitalize()
    for n in ('index','range','lefthand','bowing','chords','harmonics'): U[f'{p}_hugm_{n}']=f'https://andrewhugill.com/manuals/{i}/{n}.html'
    for n in ('range','chords','bowing','muteharmonics','plucking','construction'): U[f'{p}_hug_{n}']=f'https://andrewhugill.com/OrchestraManual/{i}_{n}.html'
    U[f'{p}_hug_s']=f'https://andrewhugill.com/OrchestraManual/{i}s.html'; U[f'{p}_hug_1']=f'https://andrewhugill.com/OrchestraManual/{i}.html'
    U[f'{p}_yam']=f'https://www.yamaha.com/en/musical_instrument_guide/{i}/mechanism/'
    U[f'{p}_berk']=f'https://www.berklee.edu/berklee-today/{i}'
    U[f'{p}_octa']=f'https://octatone.com/{i}-range/'
U['vc_wiki_thumb']='https://en.wikipedia.org/wiki/Thumb_position'; U['vc_wiki_tech']='https://en.wikipedia.org/wiki/Cello_technique'; U['vc_wiki_play']='https://en.wikipedia.org/wiki/Playing_the_cello'
U['va_wiki_scord']='https://en.wikipedia.org/wiki/Scordatura'; U['octa']='https://octatone.com/instrument-ranges/'; U['octa0']='https://octatone.com/'
for n in ('mechanism','mechanism/mechanism002.html','play','play/play002.html','play/play003.html','structure','trivia','trivia/trivia002.html'): U['vc_yam_'+re.sub(r'\W+','_',n)]='https://www.yamaha.com/en/musical_instrument_guide/cello/'+n+('' if n.endswith('html') else '/')
def g(k):
    f=O/'html'/f'{k}.html'; r=subprocess.run(['curl','-sL','--max-time','40','-A','Mozilla/5.0','-o',str(f),'-w','%{http_code} %{url_effective}',U[k]],capture_output=True,text=True).stdout
    code,url=r.split(' ',1)
    if code=='200': subprocess.run(['python3','docs/ike/tools/ike_fetch.py','--convert',str(f),str(O/'txt'/f'{k}.txt')],capture_output=True)
    return k,code,url,(O/'txt'/f'{k}.txt').stat().st_size if (O/'txt'/f'{k}.txt').exists() else 0
with F.ThreadPoolExecutor(6) as e: R=list(e.map(g,U))
json.dump({k:[c,u,n] for k,c,u,n in R},open('build/ike_p2b/fetch.json','w'))
print([(k,n) for k,c,u,n in R if c=='200']); print([(k,c) for k,c,u,n in R if c!='200'])
