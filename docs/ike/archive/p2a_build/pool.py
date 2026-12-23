import json,hashlib,sys
from pathlib import Path
sys.path.insert(0,'docs/ike/tools'); from ike_validate import norm
T=Path('build/ike_violin/txt')
TOR='https://timbreandorchestration.org/isfee/extreme-orchestration/bowed-strings/'; ST='https://personal.stevens.edu/~abrick/orchestration1/files/HMU397_notes_%s.html'; Y='https://www.yamaha.com/en/musical_instrument_guide/violin/'; U='https://phys.unsw.edu.au/jw/'; M='https://mymusictheory.com/'; W='https://en.wikipedia.org/wiki/'
P=[]
def a(stem,url,title,kind,g): 
    t=(T/f'vn_{stem}.txt').read_text(); P.append(dict(stem=f'vn_{stem}',url=url,title=title,kind=kind,origin_group=g,text_sha256=hashlib.sha256(norm(t).encode()).hexdigest(),chars=len(t)))
for s,u in (('violin','instruments/violin'),('viola','instruments/viola'),('string-basics','string-basics'),('left-hand-techniques','left-hand-techniques'),('right-hand-techniques','right-hand-techniques'),('alternative-timbres','alternative-timbres')):
    a('tor_'+s,TOR+u,f'Bowed Strings | {s} — Extreme Orchestration (Don Freund, David Cutler)','secondary','tor')
for n in ('01a','02a','02b','03a','03b','04a','05a','15'): a('st_'+n,ST%n,f'HMU 397 Orchestration notes {n} (Andy Brick, Stevens Institute of Technology)','secondary','stevens')
a('phil','https://philharmonia.co.uk/resources/instruments/violin/','Violin — Philharmonia Orchestra','secondary','philharmonia')
a('hug_index','https://andrewhugill.com/manuals/violin/index.html','Violin — The Orchestra: A User\'s Manual (Andrew Hugill, Philharmonia)','secondary','philharmonia')
a('hug_violins','https://andrewhugill.com/OrchestraManual/violins.html','Violins — The Orchestra: A User\'s Manual','secondary','philharmonia')
a('hug_secstr','https://andrewhugill.com/OrchestraManual/section_strings.html','String Section — The Orchestra: A User\'s Manual','secondary','philharmonia')
for n,t in (('mechanism','Parts'),('mechanism002','Strings'),('mechanism003','Bow'),('mechanism004','How sound is produced'),('play','Basic position'),('play002','Bowing'),('play003','Fingering'),('structure','Birth'),('structure002','Development'),('structure003','Modern violin'),('structure004','Viola'),('trivia004','Steel or gut strings')):
    d=n[:9] if n.startswith('mech') or n.startswith('stru') else n[:4] if n.startswith('play') else 'trivia'
    a('yam_'+n,Y+d+'/'+(n+'.html' if n[-1].isdigit() else ''),f'{t} — Yamaha Musical Instrument Guide: Violin','secondary','yamaha')
for s,u,t in (('unsw','violintro.html','Violin acoustics: an introduction'),('unsw3','strings.html','Strings, standing waves and harmonics'),('unsw_artic','violinarticulation.html','Articulation and vibrato on the violin'),('unsw_bows','Bows.html','The bowed string'),('unsw_harm','harmonics.html','How harmonic are harmonics?')): a(s,U+u,t+' — UNSW Music Acoustics','secondary','unsw')
for s,u,t in (('mymt_strings','orchestration/the-strings/','The Strings'),('mymt_ranges','composition/instrument-ranges-2/','Instrument Ranges'),('mymt_std','orchestration/standard-orchestral-instruments/','Standard Orchestral Instruments'),('mymt_g7','orchestration/instruments-abrsm-grade-7/','Instruments (ABRSM Grade 7)')): a(s,M+u,t+' — My Music Theory','secondary','mymusictheory')
for s in ('Violin','Playing_the_violin','Double_stop','String_harmonic','Bow_(music)','Bow_stroke','Vibrato','Pizzicato','Tremolo','Spiccato','Martelé','Staccato','Glissando','Portamento','Portato','Legato','Position_(string_technique)','Violin_family','Bowed_string_instrument','Col_legno','Bariolage','String_section'):
    import re; f='wiki_'+re.sub(r'[^A-Za-z0-9_-]','_',s); a(f,W+s,s.replace('_',' ')+' — Wikipedia','tertiary','wikipedia')
Path('docs/ike/violin').mkdir(exist_ok=True)
json.dump({"schema":"ike.source_pool.v1","date":"2026-12-23","note":"블라인드 세션과 본 조사가 함께 쓰는 자료. 이 목록을 만들 때 본문은 읽지 않았다(주소, 제목, 크기, 낱말이 나온 횟수만 봄). 네트워크에 허용된 사이트에서만 골랐다. 열리지 않아 못 본 것: IMSLP, archive.org, gutenberg.org, PMC","groups_nonencyclopedic":sorted({p['origin_group'] for p in P if p['kind']!='tertiary'}),"given":P},open('docs/ike/violin/source_pool.json','w'),ensure_ascii=False,indent=1)
print(len(P),sum(p['chars'] for p in P))
