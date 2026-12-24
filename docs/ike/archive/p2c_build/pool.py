import subprocess,re,json,hashlib,sys,concurrent.futures as F
from pathlib import Path
sys.path.insert(0,'docs/ike/tools'); from ike_fetch import html_to_text; from ike_validate import norm
O=Path('build/ike_p2c'); U={}
K='https://www.speech.kth.se/music/5_lectures/'
for x in 'introd/introd askenflt/askenflt askenflt/basmidtr askenflt/coda askenflt/hammres askenflt/keybott askenflt/measure askenflt/motions askenflt/nonlinea askenflt/pianist askenflt/stricont askenflt/stringvib askenflt/timing askenflt/voicing conklin/conklin conklin/howdoes conklin/longitudinal conklin/soundboards conklin/strings conklin/thecastiron conklin/thehammers conklin/thepianocase conklin/whereshould hall/hall hall/compare hall/complica hall/theory weinreic/about weinreic/mistuned weinreic/motion weinreic/strings weinreic/weinreic wogram/stringtension'.split():
    a,b=x.split('/'); U[f'kth_{a[:4]}_{b}']=(K+x+'.html','Five Lectures on the Acoustics of the Piano — '+x,'secondary','kth')
P='https://fundamentals-of-piano-practice.readthedocs.io/chapter1/'
for i in list(range(1,27)): U[f'fpp_II{i}']=(P+f'ch1_procedures/II.{i}.html',f'Fundamentals of Piano Practice II.{i} (Chuan C. Chang)','secondary','fpp')
for i in range(1,23): U[f'fpp_III{i}']=(P+f'ch1_topics/III.{i}.html',f'Fundamentals of Piano Practice III.{i} (Chuan C. Chang)','secondary','fpp')
for i in range(1,8): U[f'fpp_t{i}']=(P.replace('chapter1/','chapter2/')+f'CH2.{i}.html',f'Fundamentals of Piano Practice 2.{i} (Chuan C. Chang)','secondary','fpp')
B='https://www.pianobuyer.com/'
for n in ('piano-buying-basics','piano-tuning-an-introduction','regulation-voicing','the-vertical-piano-is-not-dead','voicing-and-tone','frequently-asked-questions-piano-maintenance','caring-for-your-piano','review-buying-a-grand-piano-less-than-five-feet-long','how-to-make-a-piano-room-sound-grand','petrof-gemini-a-high-end-upright-piano-with-an-epoch-making-design','two-schimmel-reviews-wilhelm-schimmel-w180-grand-and-schimmel-c121-upright','alternatively-sized-keyboards-a-university-experience','digital-piano-basics-part-1','digital-piano-basics-part-2'): U['pb_'+n[:28]]=(B+'post/'+n,n.replace('-',' ')+' — Piano Buyer','secondary','pianobuyer')
U['pb_new']=(B+'buying-a-new-piano','Buying a new piano — Piano Buyer','secondary','pianobuyer')
E='https://euphonics.org/'
for k,n in (('11_2','11-2-hitting-strings-the-piano-and-its-relatives'),('12_1','12-1-the-mechanics-of-bouncing'),('12_2_1','12-2-1-parameter-values-for-piano-simulations'),('12_2_2','12-2-2-a-scaling-law-for-piano-hammers'),('7_3','7-3-multiple-strings-and-double-decays')): U['eu_'+k]=(E+n+'/',n+' — Euphonics (Jim Woodhouse)','secondary','euphonics')
Y='https://www.yamaha.com/en/musical_instrument_guide/piano/'
for a,n in (('maintenance',2),('manufacturing',5),('mechanism',6),('play',2),('selection',3),('structure',3),('trivia',8)):
    for i in range(1,n+1): U[f'yam_{a}{i}']=(Y+a+'/'+('' if i==1 else f'{a}00{i}.html'),f'Musical Instrument Guide: Piano — {a} {i} (Yamaha)','secondary','yamaha')
T='https://timbreandorchestration.org/isfee/extreme-orchestration/keyboard/'
for n in ('introduction','piano'): U['tor_'+n]=(T+n,f'Keyboard | {n} — Extreme Orchestration (Don Freund, David Cutler)','secondary','tor')
for n in ('Piano','Action_(piano)','Double_escapement','Piano_acoustics','Piano_pedals','Piano_tuning','Soft_pedal','Sostenuto','Sustain_pedal','Arpeggio','Trill_(music)','Fingering_(music)'): U['wiki_'+re.sub(r'\W','',n)]=('https://en.wikipedia.org/wiki/'+n,n.replace('_',' ')+' — Wikipedia','tertiary','wikipedia')
for n in ('06a','06b','07','07a','08','09','10','11','12','13','14'): U['st_'+n]=(f'https://personal.stevens.edu/~abrick/orchestration1/files/HMU397_notes_{n}.html',f'HMU397 notes {n} (A. Brick, Stevens)','secondary','stevens')
U['phil_keys']=('https://philharmonia.co.uk/resources/instruments/keyboards/','Keyboards — Philharmonia Orchestra','secondary','philharmonia')
U['octa']=('https://octatone.com/instrument-ranges/','Instrument ranges — Octatone','secondary','octatone')
U['intmus_transp']=('https://intmus.github.io/inttheory/12-reading-scores/a1-insttransandrange.html','Instrument Transposition and Range — Integrated Music Theory','secondary','intmus')
def g(k):
    f=O/'html'/f'{k}.html'
    r=subprocess.run(['curl','-sL','--max-time','40','-A','Mozilla/5.0','-o',str(f),'-w','%{http_code}',U[k][0]],capture_output=True,text=True).stdout
    if r!='200': return k,r,0
    b=f.read_bytes()
    try: h=b.decode('utf-8'); enc='utf-8'
    except UnicodeDecodeError: h=b.decode('cp1252','replace'); enc='cp1252'
    t=html_to_text(h)
    if U[k][3]=='wikipedia':
        m=re.search(r'\n\s*(References|Notes|Footnotes|Citations|Sources)\s*(\[ ?edit ?\])?\s*\n',t)
        if m and m.start()>1500: t=t[:m.start()]
    (O/'txt'/f'{k}.txt').write_text(t); return k,enc,len(t)
with F.ThreadPoolExecutor(8) as e: R=list(e.map(g,U))
G=[];seen=set(); drop=[]
for k,s,n in R:
    if n<450: drop.append((k,s,n)); continue
    t=(O/'txt'/f'{k}.txt').read_text(); h=hashlib.sha256(norm(t).encode()).hexdigest()
    if h in seen or len(re.findall('piano',t,re.I))<1 or (k.startswith('st_') and len(re.findall('piano',t,re.I))<5): drop.append((k,s,n)); continue
    seen.add(h); G.append(dict(stem=k,url=U[k][0],title=U[k][1],kind=U[k][2],origin_group=U[k][3],encoding=s,text_sha256=h,chars=n,replacement_chars=t.count('\ufffd')))
json.dump(dict(schema='ike.source_pool.v1',date='2026-12-24',note='블라인드 세션과 본 조사가 함께 쓰는 피아노 자료. 본문을 읽기 전에 주소와 제목만 보고 정했다. 450자 미만, 중복, piano라는 말이 없는 문서는 도구가 뺐다',dropped=[list(x) for x in drop],groups_nonencyclopedic=sorted({x['origin_group'] for x in G if x['kind']!='tertiary'}),given=G),open('docs/ike/common/piano_source_pool.json','w'),ensure_ascii=False,indent=1)
print('뺌',drop); print(len(G),sum(x['chars'] for x in G),[(x['stem'],x['encoding'],x['replacement_chars']) for x in G if x['encoding']!='utf-8' or x['replacement_chars']])
import collections;c=collections.Counter()
for x in G:c[x['origin_group']]+=x['chars']
print(c)
