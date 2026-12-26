# load.py <실행 파일> <횟수> <동시> <CPU 부하 수> <로그 폴더> [timeout]
import subprocess,sys,os,time,collections,re
from concurrent.futures import ThreadPoolExecutor
exe,n,par,burn,out=sys.argv[1],int(sys.argv[2]),int(sys.argv[3]),int(sys.argv[4]),sys.argv[5]
to=int(sys.argv[6]) if len(sys.argv)>6 else 180
args=sys.argv[7:]
os.makedirs(out,exist_ok=True)
b=[subprocess.Popen([sys.executable,"-c","while True: pass"]) for _ in range(burn)]
def d(i):
    p=f"{out}/cwd{i:03d}"; os.makedirs(p,exist_ok=True); return p
def one(i):
    t=time.time(); f=open(f"{out}/{i:03d}.log","wb")
    try: rc=subprocess.run([exe,*args],stdout=f,stderr=subprocess.STDOUT,timeout=to,cwd=d(i)).returncode
    except subprocess.TimeoutExpired: rc="timeout"
    f.close(); txt=open(f.name,errors="replace").read()
    san=bool(re.search(r"ERROR: AddressSanitizer|WARNING: ThreadSanitizer|runtime error|LeakSanitizer",txt))
    fails=tuple(sorted(set(re.findall(r"FAIL \S*?(\w+\.cpp:\d+)",txt))))
    kind="sanitizer" if san else {0:"정상",-11:"세그폴트",-6:"abort","timeout":"timeout"}.get(rc,f"실패 rc={rc}")
    return i,kind,fails,round(time.time()-t,1)
t0=time.time()
with ThreadPoolExecutor(par) as p: r=list(p.map(one,range(n)))
for x in b: x.kill()
print("n",n,"동시",par,"부하",burn,"초",round(time.time()-t0,1))
for k,c in collections.Counter((x[1],x[2]) for x in r).most_common(): print(c,*k)
s=sorted(x[3] for x in r); print("실행 시간 min/median/max",s[0],s[n//2],s[-1]); print("비정상 번호",[x[0] for x in r if x[1] in("세그폴트","abort","timeout")][:20])
