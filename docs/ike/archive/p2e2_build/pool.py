# 문헌 받기. 본문은 화면에 내지 않고 낱말 수와 해시만 적는다.
import subprocess,re,json,hashlib,sys,time,concurrent.futures as F
from pathlib import Path
sys.path.insert(0,'docs/ike/tools'); from ike_fetch import html_to_text; from ike_validate import norm
O=Path('build/ike_brass2'); U={}
curl=lambda u:subprocess.run(['curl','-sL','--max-time','60','-A','Mozilla/5.0 (IKE source check)',u],capture_output=True).stdout
for i in('trombone','tuba'):
    base=f'https://www.yamaha.com/en/musical_instrument_guide/{i}/'; h=curl(base).decode('utf8','replace')
    for u in sorted({base}|{'https://www.yamaha.com'+x.split('.com')[-1] for x in re.findall(r'href="([^"#]+)"',h) if f'/en/musical_instrument_guide/{i}/' in x and not re.search('maintenance|manufactur',x)}):
        k=re.sub(r'\W','',u.split(f'/{i}/')[1].split('/')[-1].replace('.html','') or u.split(f'/{i}/')[1]) or 'index'
        U[f'yam_{i[:2]}_{k}']=(u,f'Musical Instrument Guide: {i.title()} — {k} (Yamaha)','secondary','yamaha')
    U['phil_'+i]=(f'https://philharmonia.co.uk/resources/instruments/{i}/',f'{i.title()} — Philharmonia Orchestra','secondary','philharmonia')
H='https://andrewhugill.com/OrchestraManual/'
for n in ['trombones','tubas','section_brass','section_brass_combinations','section_brass_solos','harmonicseries','ranges']+[f'{i}_{x}' for i in('trombone','tuba') for x in('articulations','construction','effects','extended','mutes','player','range')]: U['hug_'+n]=(H+n+'.html',f"The Orchestra: A User's Manual — {n} (Andrew Hugill)",'secondary','philharmonia')
T='https://timbreandorchestration.org/'
for n in('introduction','trombone','tuba','scoring'): U['tor_'+n.replace('-','_')]=(T+'isfee/extreme-orchestration/brass/'+n,f'Brass | {n} — Extreme Orchestration (Don Freund, David Cutler)','secondary','tor')
for n in('trombone','tuba','bass-trombone'): U['torall_'+n.replace('-','_')]=(T+'all-instruments/'+n,f'{n} — Timbre and Orchestration Resource','secondary','tor')
R=T+'tor/modules/instruments/resources/'
U['om_trombones']=('https://souslaloupe.orchestremetropolitain.com/en/instruments/trombones','Trombones — Orchestre Métropolitain','secondary','orchestre_metropolitain')
U['om_tuba']=('https://souslaloupe.orchestremetropolitain.com/en/instruments/tuba','Tuba — Orchestre Métropolitain','secondary','orchestre_metropolitain')
for i in('bass-trombone','tenor-trombone','trombone','bass-tuba','contrabass-tuba','tuba'):
    U['tormod_'+i.replace('-','_')]=(R+i+'/brief-description',f'{i}: brief description — Timbre and Orchestration Resource','secondary','tor'); U['vsl_'+i.replace('-','_')]=(R+i+'/introduction/brief-description/vsl',f'{i}: Brief Description — Vienna Symphonic Library(Timbre and Orchestration Resource에 실림)','vendor_library','vsl')
for n in('trombone','tuba','brass','brassa','brassa2','brasscon','harmon'): U['hyp_'+n]=(f'http://hyperphysics.phy-astr.gsu.edu/hbase/Music/{n}.html',f'HyperPhysics — {n} (C. R. Nave, Georgia State University)','secondary','hyperphysics')
for n in('05a','06a','06b','07a','07b','08a','10','11','13','14','15','xtra'): U['st_'+n]=(f'https://personal.stevens.edu/~abrick/orchestration1/files/HMU397_notes_{n}.html',f'HMU397 notes {n} (A. Brick, Stevens)','secondary','stevens')
for n in sys.argv[1:]: U['eu_'+re.sub(r'\W','_',n)[:28]]=('https://euphonics.org/'+n+'/',f'Euphonics {n} (Jim Woodhouse)','secondary','euphonics')
for n in('Trombone','Tuba','Types_of_trombone','Contrabass_tuba','Brass_instrument','Mute_(music)','Tonguing','Embouchure','Slide_(wind_instrument)','Valve_(brass)','Bass_trombone'): U['wiki_'+re.sub(r'\W','',n)]=('https://en.wikipedia.org/wiki/'+n,n.replace('_',' ')+' — Wikipedia','tertiary','wikipedia')
def g(k):
    f=O/'html'/f'{k}.html'
    if not f.exists() or f.stat().st_size<500:
        r=subprocess.run(['curl','-sL','--max-time','60','-A','Mozilla/5.0 (IKE source check)','-o',str(f),'-w','%{http_code}',U[k][0]],capture_output=True,text=True).stdout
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
with F.ThreadPoolExecutor(8) as e: Rz=list(e.map(g,[k for k in U if k not in W]))
for k in W: Rz.append(g(k)); time.sleep(1.5)
G=[];seen=set();drop=[]
for r in Rz:
    k,s,n=r[:3]; p=O/'txt'/f'{k}.txt'
    if n<250: drop.append((k,s,n)); p.unlink(missing_ok=True); continue
    t=p.read_text(); h=hashlib.sha256(norm(t).encode()).hexdigest(); a=len(re.findall('trombon',t,re.I)); b=len(re.findall(r'\btuba',t,re.I)); br=len(re.findall('brass',t,re.I))
    if h in seen or a+b+br<2: drop.append((k,s,n,a,b)); p.unlink(); continue
    seen.add(h); d=dict(stem=k,url=U[k][0],title=U[k][1],kind=U[k][2],origin_group=U[k][3],encoding=s,text_sha256=h,chars=n,trombone_mentions=a,tuba_mentions=b,brass_mentions=br,replacement_chars=t.count('\ufffd'))
    if len(r)>3 and r[3] and k.startswith('wiki'): d['permalink']=f'https://en.wikipedia.org/w/index.php?oldid={r[3]}'
    G.append(d); (Path('build/ike_cache/txt')/f'{k}.txt').write_text(t)
json.dump(dict(schema='ike.source_pool.v1',date='2026-12-25',note='본문을 읽기 전에 주소와 낱말 수만 보고 골랐다. 이 환경의 네트워크가 여는 사이트만 있다. 제조사 다수, 국제 호른 협회, 국제 트럼펫 길드, UNSW 음향학, 교본, 관현악법 책은 열리지 않거나 받지 못했다. 두 악기가 같은 목록을 쓴다',given=G,dropped=[list(map(str,x)) for x in drop]),open('docs/ike/common/low_brass_source_pool.json','w'),ensure_ascii=False,indent=1)
for x in G: print(x['stem'],x['chars'],x['trombone_mentions'],x['tuba_mentions'],x['replacement_chars'] or '',end=' | ')
print('\n뺌',drop)
