# 문헌 받기. 본문은 읽지 않고 낱말 수와 해시만 적는다.
import subprocess,re,json,hashlib,sys,concurrent.futures as F
from pathlib import Path
sys.path.insert(0,'docs/ike/tools'); from ike_fetch import html_to_text; from ike_validate import norm
O=Path('build/ike_timpani'); U={}
Y='https://www.yamaha.com/en/musical_instrument_guide/timpani/'
for n in ('','manufacturing/','mechanism/','mechanism/mechanism002.html','play/play002.html','play/play003.html','play/play006.html','selection/','structure/','structure/structure003.html','structure/structure004.html','trivia/','trivia/trivia003.html','trivia/trivia005.html','trivia/trivia007.html','trivia/trivia008.html'):
    k=re.sub(r'\W','',n.split('/')[-1].replace('.html','') or n) or 'index'; U['yam_'+k]=(Y+n,f'Musical Instrument Guide: Timpani — {k} (Yamaha)','secondary','yamaha')
P='https://philharmonia.co.uk/resources/instruments/'
U['phil_timpani']=(P+'timpani/','Timpani — Philharmonia Orchestra','secondary','philharmonia'); U['phil_percussion']=(P+'percussion/','Percussion — Philharmonia Orchestra','secondary','philharmonia')
H='https://andrewhugill.com/OrchestraManual/'
for n in ('percussion','percussion_beatersadvice','percussion_beaterscatalogue','percussion_effects','section_percussion'): U['hug_'+n]=(H+n+'.html',f"The Orchestra: A User's Manual — {n} (Andrew Hugill)",'secondary','philharmonia')
T='https://timbreandorchestration.org/'
for n in ('introduction','drums','scoring','mallet-percussion'): U['tor_'+n]=(T+'isfee/extreme-orchestration/percussion/'+n,f'Percussion | {n} — Extreme Orchestration (Don Freund, David Cutler)','secondary','tor')
U['torall_timpani']=(T+'all-instruments/timpani','Timpani — Timbre and Orchestration Resource','secondary','tor')
R=T+'tor/modules/instruments/resources/'
U['vsl_brief']=(R+'timpani/brief-description','Timpani: Brief Description — Vienna Symphonic Library(Timbre and Orchestration Resource에 실림)','vendor_library','vsl')
U['tormod_om']=(R+'timpani/orchestre-metropolitain-2c53a-b6y3w-5tdhe-75nrb-7jrt4-t6wdn-sgg3x','Timpani — Orchestre Métropolitain, Timbre and Orchestration Resource','secondary','orchestre_metropolitain')
E='https://euphonics.org/'
for n in ('3-6-tuned-drums','3-6-1-vibration-modes-of-a-circular-drum','degenerate-modes-of-a-drum','12-1-the-mechanics-of-bouncing','12-1-2-the-maximum-bandwidth-of-a-bouncing-hammer','3-3-marimbas-and-xylophones'): U['eu_'+re.sub(r'\W','_',n)[:24]]=(E+n+'/',n+' — Euphonics (Jim Woodhouse)','secondary','euphonics')
for n in ('timpani','cirmem','percus'): U['hyp_'+n]=(f'http://hyperphysics.phy-astr.gsu.edu/hbase/Music/{n}.html',f'HyperPhysics — {n} (C. R. Nave, Georgia State University)','secondary','hyperphysics')
for n in ('01a','11','13','14','xtra'): U['st_'+n]=(f'https://personal.stevens.edu/~abrick/orchestration1/files/HMU397_notes_{n}.html',f'HMU397 notes {n} (A. Brick, Stevens)','secondary','stevens')
for n in ('Timpani','Drum_roll','Percussion_mallet','Percussion_instrument','Damping_(music)','Vibrations_of_a_circular_membrane'): U['wiki_'+re.sub(r'\W','',n)]=('https://en.wikipedia.org/wiki/'+n,n.replace('_',' ')+' — Wikipedia','tertiary','wikipedia')
def g(k):
    f=O/'html'/f'{k}.html'
    if not f.exists() or f.stat().st_size<500:
        r=subprocess.run(['curl','-sL','--max-time','40','-A','Mozilla/5.0 (IKE source check)','-o',str(f),'-w','%{http_code}',U[k][0]],capture_output=True,text=True).stdout
        if r!='200': f.unlink(missing_ok=True); return k,r,0
    b=f.read_bytes()
    try: h=b.decode('utf-8'); enc='utf-8'
    except UnicodeDecodeError: h=b.decode('cp1252','replace'); enc='cp1252'
    rev=re.search(r'"wgRevisionId":(\d+)',h); t=html_to_text(h)
    if U[k][3]=='wikipedia':
        m=re.search(r'\n\s*(References|Notes|Footnotes|Citations|Sources)\s*(\[ ?edit ?\])?\s*\n',t)
        if m and m.start()>1500: t=t[:m.start()]
    (O/'txt'/f'{k}.txt').write_text(t); return k,enc,len(t),rev and rev[1]
W=[k for k in U if k.startswith('wiki')]
with F.ThreadPoolExecutor(6) as e: R=list(e.map(g,[k for k in U if k not in W]))
import time
for k in W: R.append(g(k)); time.sleep(2)
G=[];seen=set(); drop=[]
for r in R:
    k,s,n=r[:3]
    if n<250: drop.append((k,s,n)); (O/'txt'/f'{k}.txt').unlink(missing_ok=True); continue
    t=(O/'txt'/f'{k}.txt').read_text(); h=hashlib.sha256(norm(t).encode()).hexdigest(); c=len(re.findall('timpan|kettle ?drum',t,re.I))
    if h in seen or (c<1 and k!='phil_percussion' and not k.startswith('hug_') and not k.startswith('eu_')): drop.append((k,s,n,c)); (O/'txt'/f'{k}.txt').unlink(); continue
    seen.add(h); d=dict(stem=k,url=U[k][0],title=U[k][1],kind=U[k][2],origin_group=U[k][3],encoding=s,text_sha256=h,chars=n,timpani_mentions=c,replacement_chars=t.count('\ufffd'))
    if len(r)>3 and r[3] and k.startswith('wiki'): d['permalink']=f'https://en.wikipedia.org/w/index.php?oldid={r[3]}'
    G.append(d); (Path('build/ike_cache/txt')/f'{k}.txt').write_text(t)
json.dump(dict(schema='ike.source_pool.v1',date='2026-12-24',note='본문을 읽기 전에 주소와 낱말 수만 보고 골랐다. 이 환경의 네트워크가 여는 사이트만 있다. 제조사(Adams, Ludwig, Majestic), 말렛 제조사, 교본, 관현악법 책은 열리지 않아 없다',given=G,dropped=drop),open('docs/ike/timpani/source_pool.json','w'),ensure_ascii=False,indent=1)
for x in G: print(x['stem'],x['chars'],x['timpani_mentions'],x['replacement_chars'],x['encoding'])
print('뺌',drop)
