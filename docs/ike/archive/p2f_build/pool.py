# 더블베이스 문헌 받기. 본문은 화면에 내지 않고 낱말 수와 해시만 적는다(p2e2_build/pool.py를 옮김).
import subprocess,re,json,hashlib,sys,time,concurrent.futures as F
from pathlib import Path
sys.path.insert(0,'docs/ike/tools'); from ike_fetch import html_to_text; from ike_validate import norm
O=Path('build/ike_bass'); U={}
T='https://timbreandorchestration.org/'; E=T+'isfee/extreme-orchestration/bowed-strings/'; R=T+'tor/modules/instruments/resources/'
TA='Extreme Orchestration (Don Freund, David Cutler)'
U['tor_bass']=(E+'instruments/bass',f'Bowed Strings | Bass — {TA}','secondary','tor')
for n in('string-basics','left-hand-techniques','right-hand-techniques','alternative-timbres'): U['tor_'+n]=(E+n,f'Bowed Strings | {n} — {TA}','secondary','tor')
for k,u in dict(all='all-instruments/contrabass',blog_tip='blog/2022/9/1/double-bass-techniques-for-the-tip-of-the-bow').items(): U['tor_'+k]=(T+u,f'{u} — Timbre and Orchestration Resource','secondary','tor')
for k,u in dict(torres_brief='contrabass/brief-description',torres_vsl='contrabass/introduction/brief-description/vsl',torres_portal='contrabass/academic-bass-portal',torres_modern='contrabass/extended-techniques/modern-double-bass',torres_om='contrabass/orchestre-metropolitain-h7cl4').items(): U[k]=(R+u,f'{u} — Timbre and Orchestration Resource에 실린 글','secondary','tor')
U['phil_bass']=('https://philharmonia.co.uk/resources/instruments/double-bass/','Double Bass — Philharmonia Orchestra','secondary','philharmonia')
H='https://andrewhugill.com/'
for n in('basses','bass_bowing','bass_chords','bass_construction','bass_extended','bass_lefthand','bass_muteharmonics','bass_player','bass_plucking','bass_range','section_strings','ranges','harmonicseries'): U['hug_'+n]=(H+'OrchestraManual/'+n+'.html',f"The Orchestra: A User's Manual — {n} (Andrew Hugill, Philharmonia)",'secondary','philharmonia')
for n in('index','bowing','chords','construction','extended','lefthand','mute','player','plucking','range'): U['hugm_'+n]=(H+'manuals/bass/'+n+'.html',f'Bass manual — {n} (Andrew Hugill, Philharmonia)','secondary','philharmonia')
for n in('01a','01b','02a','02b','03a','03b','04a','04b','05a','14','15','xtra'): U['st_'+n]=(f'https://personal.stevens.edu/~abrick/orchestration1/files/HMU397_notes_{n}.html',f'HMU397 notes {n} (A. Brick, Stevens)','secondary','stevens')
M='https://mymusictheory.com/'
for k,u in dict(strings='orchestration/the-strings/',ranges='composition/instrument-ranges-2/',std='orchestration/standard-orchestral-instruments/',g7='orchestration/instruments-abrsm-grade-7/').items(): U['mymt_'+k]=(M+u,f'{u} (My Music Theory)','secondary','mymusictheory')
for k,u in dict(strings='strings.html',bows='Bows.html',harm='harmonics.html').items(): U['unsw_'+k]=('https://phys.unsw.edu.au/jw/'+u,f'{u} (UNSW Music Acoustics)','secondary','unsw')
for n in('bass','strins'): U['hyp_'+n]=(f'http://hyperphysics.phy-astr.gsu.edu/hbase/Music/{n}.html',f'HyperPhysics — {n} (C. R. Nave, Georgia State University)','secondary','hyperphysics')
for n in('Double_bass','Thumb_position','Double_stop','String_harmonic','Violin_family','String_section','Bow_(music)','Pizzicato','Slapping_(music)','Walking_bass','Position_(string_technique)','Stringed_instrument_tunings','Transposing_instrument','Mute_(music)','List_of_double_bassists_in_popular_music'): U['wiki_'+re.sub(r'\W','',n)]=('https://en.wikipedia.org/wiki/'+n,n.replace('_',' ')+' — Wikipedia','tertiary','wikipedia')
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
    t=p.read_text(); h=hashlib.sha256(norm(t).encode()).hexdigest(); a=len(re.findall(r'double[- ]?bass(?!oon)|contrabass(?!oon)|\bbass(es|ist|ists)\b|string bass|upright bass',t,re.I)); b=len(re.findall('string',t,re.I))
    if h in seen or a+b<2: drop.append((k,s,n,a,b)); p.unlink(); continue
    seen.add(h); d=dict(stem=k,url=U[k][0],title=U[k][1],kind=U[k][2],origin_group=U[k][3],encoding=s,text_sha256=h,chars=n,bass_mentions=a,string_mentions=b,replacement_chars=t.count('\ufffd'))
    if len(r)>3 and r[3] and k.startswith('wiki'): d['permalink']=f'https://en.wikipedia.org/w/index.php?oldid={r[3]}'
    G.append(d); (Path('build/ike_cache/txt')/f'{k}.txt').write_text(t)
json.dump(dict(schema='ike.source_pool.v1',date='2026-12-26',note='본문을 읽기 전에 주소와 낱말 수만 보고 골랐다. 이 환경의 네트워크가 여는 사이트만 있다. Yamaha에는 더블베이스 안내가 없다(404). VSL, Orchestre Métropolitain, Britannica, 국제 베이시스트 협회, 연주자 블로그, 교본과 관현악법 책은 열리지 않거나 받지 못했다',given=G,dropped=[list(map(str,x)) for x in drop]),open('docs/ike/double_bass/source_pool.json','w'),ensure_ascii=False,indent=1)
for x in G: print(x['stem'],x['chars'],x['bass_mentions'],x['replacement_chars'] or '',end=' | ')
print('\n뺌',drop)
