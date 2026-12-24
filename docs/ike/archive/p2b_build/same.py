# 푼 사본이 원본과 같은 소리인가 (sfizz)
import numpy as np
from sonaria.engine import native as N
S="/home/user/peastman/sso/Sonatina Symphonic Orchestra/Strings - Notation/"
def r(p,k):
    e=N.load()[0].Engine(48000.,4096,960); t=e.add_track("p","sfizz",str(p),0,0,64,True); e.panic(); e.render(4096,512); e.live_note(t,k,100,True); x=np.asarray(e.render(48000,480)).copy(); e.shutdown(); return x
for i,ks in(('Viola',(50,67,83)),('Cello',(38,57,80))):
    for a in('Sustain','Staccato','Pizzicato','Harmonics'):
        o=[]
        for k in ks:
            x,y=r(S+f'{i} Solo {a}.sfz',k),r(f'build/ike_bowed/sso/{i}/{i}Solo{a}.sfz',k); o.append((round(20*np.log10(abs(x).max()+1e-12),1),round(20*np.log10(abs(x-y).max()+1e-12),1)))
        print(i,a,'(원본 피크, 차이)',o)
