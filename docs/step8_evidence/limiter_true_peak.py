import sys; sys.path.insert(0, sys.argv[1])
import sonaria_native as m, numpy as np
from sonaria.audio.loudness import true_peak, db
t=np.arange(48000*4)/48000; r=np.random.default_rng(1); S={}
for f in (60,997,5001,11999): S[f"sine{f}"]=np.sin(2*np.pi*f*t+.7)
S["noise"]=r.standard_normal(len(t))*.3; S["square100"]=np.sign(np.sin(2*np.pi*100*t)); q=np.zeros(len(t)); q[::4801]=1; S["impulse"]=q
S["burst"]=np.sin(2*np.pi*8000*t)*(np.sin(2*np.pi*3*t)>0.6)
for k,x in S.items():
    e=m.Engine(48000.,4096,960); a=e.add_track("a","audio"); e.load_audio_buffer(1,np.ascontiguousarray(np.stack([x,x],1).astype('f4'))); e.set_audio_regions([(a,0,len(x),0,0.,1)])
    e.set_master_effect_chain([("builtin.limiter","l")]); e.set_master_effect_param("l","drive_db",12.); e.set_master_effect_param("l","ceiling_db",-1.); e.play()
    y=e.render_chunk(len(x),512,[])[0]; mt=e.meters()["true_peak"]; f=np.concatenate([y[:-4800],y[-4800:]*np.linspace(1,0,4800)[:,None]]); print("engine",round(db(mt),3),"faded",round(db(true_peak(f)),3),end=" | "); print(k, round(db(true_peak(y)),3), round(db(float(np.abs(y).max())),3)); e.shutdown()
