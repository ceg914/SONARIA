# 단체가 다른 자료 사이에 9낱말 넘게 그대로 겹치는 곳을 찾는다(재인용 확인).
import json,re,glob,itertools
P={s['stem']:s['origin_group'] for s in json.load(open('docs/ike/double_bass/source_pool.json'))['given']}; N=9
W={k:re.findall(r"[a-z0-9']+",open(f'build/ike_bass/txt/{k}.txt').read().lower()) for k in P}
S={}
for k,w in W.items():
    for i in range(len(w)-N+1): S.setdefault(tuple(w[i:i+N]),{}).setdefault(k,i)
out={}
for g,ks in S.items():
    for a,b in itertools.combinations(sorted(ks),2):
        if P[a]!=P[b]: out.setdefault((a,b),[]).append(ks[a])
rows=[]
for (a,b),pos in out.items():
    pos=sorted(set(pos)); runs=[]
    for p in pos:
        if runs and p<=runs[-1][1]+1: runs[-1][1]=p
        else: runs.append([p,p])
    rows.append(dict(a=a,b=b,groups=[P[a],P[b]],runs=[' '.join(W[a][s:e+N]) for s,e in runs]))
json.dump(dict(schema='ike.overlap.v1',words=N,note='같은 문장이 있으면 어느 쪽이 먼저인지와 관계없이 독립 출처 하나로 센다',rows=rows),open('docs/ike/double_bass/source_overlap.json','w'),ensure_ascii=False,indent=1)
seen=set()
for r in rows:
    for x in r['runs']:
        if x not in seen: seen.add(x); print(r['a'],r['b'],'|',x[:260])
