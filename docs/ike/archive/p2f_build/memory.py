# 엔진마다 새 프로세스에서 음원을 올리고 음을 낸 뒤 상주 메모리(RSS)를 잰다. 한 번 잰 값이다
import subprocess,sys,json,os
S='/home/user/samples'; A=[('sfizz',f'{S}/vsco2ce/Contrabass-KS.sfz',84),('liquidsfz',f'{S}/vsco2ce/ContrabassSusVB.sfz',None),('sfizz',f'{S}/vsco2ce/ContrabassSusVB.sfz',None),('sfizz','build/ike_bass/sso/BassSoloSustain/BassSoloSustain.sfz',None),('sfizz','build/ike_bass/sso/BassesSustain/BassesSustain.sfz',None),('fluidsynth','/usr/share/sounds/sf2/FluidR3_GM.sf2',43),('fluidsynth','/usr/share/sounds/sf2/TimGM6mb.sf2',43)]
C='''
import sys,os,time,json;sys.path[:0]=["src"]
from sonaria.engine import native as N
import numpy as np
r=lambda:int(open("/proc/self/statm").read().split()[1])*os.sysconf("SC_PAGE_SIZE")/2**20
be,f,k=sys.argv[1:4]; e=N.load()[0].Engine(48000.0,4096,960); a=r(); t0=time.time(); t=e.add_track("p",be,f,0,43 if k=="43" else 0,256,True); s=time.time()-t0; b=r()
pk=0
if k=="84": e.live_note(t,84,1,True); e.render(4800,512); e.live_note(t,84,0,False)
for n in range(28,58,2): e.live_note(t,n,100,True); pk=max(pk,float(np.abs(np.asarray(e.render(24000,512))).max())); e.live_note(t,n,0,False)
print(json.dumps(dict(load_s=round(s,2),after_load_mb=round(b-a,1),after_play_mb=round(r()-a,1),peak=round(pk,3))))
'''
out=[]
for be,f,k in A:
    p=subprocess.run([sys.executable,'-c',C,be,f,str(k)],capture_output=True,text=True); q=dict(engine=be,patch=f.split('/')[-1],exit=p.returncode,**(json.loads(p.stdout) if p.returncode==0 else dict(error=p.stderr[-300:]))); out.append(q); print(q)
json.dump(dict(note='빈 엔진보다 늘어난 상주 메모리(MB). 한 번 잰 값. 28~56번 15개 음을 0.5초씩 냈다',rows=out),open('docs/ike/double_bass/memory.json','w'),ensure_ascii=False,indent=1)
