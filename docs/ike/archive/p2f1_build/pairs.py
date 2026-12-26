import sys,json,glob,itertools
sys.path.insert(0,'docs/ike/tools');import ike_overlap as o
from pathlib import Path
CA=Path('build/ike_cache/txt')
W={g.split('/')[-1][:-4]:o.words(open(g).read()) for g in glob.glob('build/p2f1/wiki/*.txt')}
BOW=dict(violin='VLN-I-035 VLN-I-039 VLN-I-040 VLN-I-041 VLN-I-042 VLN-I-044 VLN-I-062 VLN-I-060'.split(),viola='VLA-I-026 VLA-I-033 VLA-I-034 VLA-I-035 VLA-I-036 VLA-I-044 VLA-I-057 VLA-I-043'.split(),cello='VCL-I-031 VCL-I-039 VCL-I-040 VCL-I-041 VCL-I-042 VCL-I-050 VCL-I-063 VCL-I-049'.split(),double_bass='DBS-I-048 DBS-I-049 DBS-I-050 DBS-I-051 DBS-I-052 DBS-I-053 DBS-I-043 DBS-I-078'.split())
for i in BOW:
  d=json.load(open(f'docs/ike/{i}/research.json'));S={s['source_id']:s for s in d['sources']}
  T={s['cache_stem']:o.sentences((CA/f"{s['cache_stem']}.txt").read_text(errors='replace')) for s in S.values() if s.get('cache_stem')}
  print('==',i,d['criteria_version'])
  for c in d['claims']:
    if c['verdict'] not in('approved','conditional'):continue
    ev=[(S[e['source_id']]['origin_group'],e) for e in c['evidence'] if e['supports']=='yes' and e.get('source_id') in S]
    st=[]
    for g,e in ev:
      if g=='stevens':
        t=T[S[e['source_id']]['cache_stem']];a,b=o.locate(t,e['excerpt'])
        if a>=0:
          m=max((*o.longest_run(o.words(' '.join(t[a:b+1])),w),k) for k,w in W.items())
          if m[0]>=5: st.append(m)
    if st and not any(g=='philharmonia' for g,_ in ev): print(' ST=wiki',c['id'],c['tier'],c['verdict'],sorted({g for g,_ in ev}),st)
    if c['id'] in BOW[i]:
      best={}
      for (g1,e1),(g2,e2) in itertools.permutations(ev,2):
        if g1==g2: continue
        t=T[S[e1['source_id']]['cache_stem']];a,b=o.locate(t,e1['excerpt'])
        # 상대 단체의 모든 페이지
        for s in S.values():
          if s['origin_group']==g2 and s.get('cache_stem'):
            r=o.longest_run(o.words(' '.join(t[a:b+1])),[w for x in T[s['cache_stem']] for w in o.words(x)])
            if r[0]>best.get((g1,g2),(0,))[0]: best[(g1,g2)]=r
      print(' BOW',c['id'],c['tier'],c['profile_field'],sorted({g for g,_ in ev}),{k:v for k,v in best.items() if v[0]>=5})
