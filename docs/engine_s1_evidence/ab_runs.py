# 수정 전/후를 같은 묶음 안에서 번갈아 실행
import subprocess,sys,collections,re,time,random
from concurrent.futures import ThreadPoolExecutor
S,n,par,burn,seed=sys.argv[1],int(sys.argv[2]),int(sys.argv[3]),int(sys.argv[4]),int(sys.argv[5])
random.seed(seed); jobs=[w for _ in range(n) for w in random.sample(["pre","post"],2)]
b=[subprocess.Popen([sys.executable,"-c","while True: pass"]) for _ in range(burn)]
def one(w):
    p=subprocess.run([f"{S}/{w}/test_step2_engine"],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=180)
    t=p.stdout.decode(errors="replace"); f=set(re.findall(r"FAIL \S*?cpp:(\d+)",t))
    m=re.search(r"deadline:.*?worst=([\d.]+)",t); return w,p.returncode,f,float(m[1]) if m else None
with ThreadPoolExecutor(par) as p: r=list(p.map(one,jobs))
for x in b: x.kill()
for w in("pre","post"):
    q=[x for x in r if x[0]==w]; c=collections.Counter(l for x in q for l in x[2]); s=sorted(x[3] for x in q if x[3])
    print(w,len(q),"정상",sum(x[1]==0 for x in q),"세그폴트",sum(x[1]==-11 for x in q),"rc",dict(collections.Counter(x[1] for x in q)),"행",dict(c),"worst 중앙값",s[len(s)//2],"p90",s[int(len(s)*.9)])
