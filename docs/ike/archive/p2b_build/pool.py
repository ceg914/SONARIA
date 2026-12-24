import json,hashlib,sys,shutil,re
from pathlib import Path
sys.path.insert(0,'docs/ike/tools'); from ike_validate import norm
A=Path('build/ike_bowed/txt'); VT=Path('build/ike_violin/txt'); vp={p['stem']:p for p in json.load(open('docs/ike/violin/source_pool.json'))['given']}
SH=['vn_tor_string-basics','vn_tor_left-hand-techniques','vn_tor_right-hand-techniques','vn_tor_alternative-timbres','vn_st_01a','vn_st_02a','vn_st_02b','vn_st_03a','vn_st_03b','vn_st_04a','vn_mymt_strings','vn_mymt_ranges','vn_mymt_std','vn_mymt_g7','vn_unsw3','vn_unsw_bows','vn_wiki_Double_stop','vn_wiki_String_harmonic','vn_wiki_Violin_family','vn_wiki_String_section']
def meta(s,inst):
    n=s[3:]; B='https://andrewhugill.com/'
    if n=='tor': return f'https://timbreandorchestration.org/isfee/extreme-orchestration/bowed-strings/instruments/{inst}',f'Bowed Strings | {inst} — Extreme Orchestration (Don Freund, David Cutler)','secondary','tor'
    if n=='phil': return f'https://philharmonia.co.uk/resources/instruments/{inst}/',f'{inst.capitalize()} — Philharmonia Orchestra','secondary','philharmonia'
    if n.startswith('hugm_'): return f'{B}manuals/{inst}/{n[5:]}.html',f"{inst.capitalize()} {n[5:]} — The Orchestra: A User's Manual (Andrew Hugill, Philharmonia)",'secondary','philharmonia'
    if n=='hug_s': return f'{B}OrchestraManual/{inst}s.html',f"{inst.capitalize()}s — The Orchestra: A User's Manual (Andrew Hugill)",'secondary','philharmonia'
    if n.startswith('hug_'): return f'{B}OrchestraManual/{inst}_{n[4:]}.html',f"{inst.capitalize()} {n[4:]} — The Orchestra: A User's Manual (Andrew Hugill)",'secondary','philharmonia'
    w={'wiki':inst.capitalize(),'wiki_thumb':'Thumb_position','wiki_tech':'Cello_technique','wiki_play':'Playing_the_cello','wiki_scord':'Scordatura'}[n]
    return 'https://en.wikipedia.org/wiki/'+w,w.replace('_',' ')+' — Wikipedia','tertiary','wikipedia'
for inst,p in(('viola','va'),('cello','vc')):
    out=Path(f'build/ike_bowed/{inst}'); shutil.rmtree(out,ignore_errors=True); out.mkdir(); G=[]; seen=set()
    for s in SH: shutil.copy(VT/f'{s}.txt',out); G.append(vp[s])
    for f in sorted(A.glob(f'{p}_*.txt')):
        t=f.read_text(); 
        if f.stem.split('_')[1]=='wiki':
            m=re.search(r'\n\s*(References|Notes|Footnotes|Citations|Sources)\s*(\[ ?edit ?\])?\s*\n',t)
            if m and m.start()>1500: t=t[:m.start()]
        h=hashlib.sha256(norm(t).encode()).hexdigest()
        if len(t)<450 or 'links' in f.stem or h in seen: print('뺌',f.stem,len(t)); continue
        seen.add(h); (out/f.name).write_text(t); u,ti,k,g=meta(f.stem,inst); G.append(dict(stem=f.stem,url=u,title=ti,kind=k,origin_group=g,text_sha256=h,chars=len(t)))
    json.dump(dict(schema='ike.source_pool.v1',date='2026-12-24',note='블라인드 세션과 본 조사가 함께 쓰는 자료. 본문을 읽기 전에 정했다. vn_로 시작하는 것은 바이올린 조사 때 받은 활현악기 공통 문서와 여러 악기를 다루는 문서다',groups_nonencyclopedic=sorted({x['origin_group'] for x in G if x['kind']!='tertiary'}),given=G),open(f'docs/ike/{inst}/source_pool.json','w'),ensure_ascii=False,indent=1)
    print(inst,len(G),sum(x['chars'] for x in G))
