# 드러난 이상을 가르는 보조 측정. 판정은 바꾸지 않는다.
import sys,json; sys.path[:0]=['docs/ike/tools','build/ike_p2c']
from ike_piano_probe import *; from attack_only import S,write; from ike_patch_probe import parse_sfz
out={}
def fit(x,key):
    """비조화성 B를 함께 맞춘 기본 주파수. f_n = n f0 sqrt(1+B n^2). 기대 음의 ±150센트와 ±옥타브 안에서 찾는다."""
    x=x.mean(axis=1); n=2**18; w=x*np.hanning(len(x)); s=np.abs(np.fft.rfft(w,n)); s=s/s.max(); fr=SR/n; L=20*np.log10(s+1e-6)+70; L[L<0]=0
    best=(-1,)
    for octv in (-12,0,12):
        for c in np.arange(-150,150.1,1.0):
            f0=440*2**((key+octv-69+c/100)/12)
            for B in (0,1e-5,3e-5,6e-5,1e-4,1.5e-4,2e-4,3e-4,4e-4,6e-4,1e-3,2e-3):
                h=np.arange(1,13); f=h*f0*np.sqrt(1+B*h*h); f=f[f<9000]; i=np.round(f/fr).astype(int); r=max(1,int(1.0/fr)); v=np.mean([L[a-1:a+2].max() for a in i])
                if octv==-12: v=min(v,np.mean([L[a-1:a+2].max() for a in i[::2]]))
                if v>best[0]+(.5 if best[0]>0 else 0)*0: best=(v,octv,round(float(c),1),B)
    return dict(octave=best[1],cents_f0=best[2],first_partial_cents=round(best[2]+1200*np.log2(np.sqrt(1+best[3])),1),B=best[3])
P={'kawai':(21,22,23,30,47,48),'knight':(21,23,24,27,28,35,36,40,44),'yamaha_u':(21,24,27,36,40,45,63)}
out['pitch_with_inharmonicity']={k:{q:fit(Src(Path(f'build/ike_p2c/atk/{k}/{k}_attack.sfz'))(note(q,100,off=None),2.6)[int(.35*SR):],q) for q in v} for k,v in P.items()}
r=Src(S['knight']); ped=(0.0,'cc',64,127); p=r([ped],1.5); out['knight_pedal_noise']={'pedal_only_rms_dbfs':round(rms(p,0,1.5),1),'peak_dbfs':round(db(np.abs(p).max()),1)}
d=r(note(48,off=None,more=(ped,)),1.5)-r(note(48,off=None),1.5); out['knight_pedal_noise']['pp06_diff_minus_pedal_only_db']=round(rms(d-p,0,1.5),1)
nr=Src(Path('build/ike_p2c/atk/knight/knight_attack.sfz')); ks=range(36,97); ev=lambda i,k:[(.05+.15*i,'on',k,90),(.15+.15*i,'off',k,0)]
mix=nr([ped]+[x for i,k in enumerate(ks) for x in ev(i,k)],10.2); tot=sum(nr([ped]+ev(i,k),10.2).astype(float) for i,k in enumerate(ks)); out['knight_pp09_without_pedal_noise_db']=round(rms(mix-tot,0,10.2)-rms(tot,0,10.2),1)
q=Path('build/ike_p2c/atk/yamaha_u/yamaha_u_rr1.sfz').resolve(); write(S['yamaha_u'],q,lambda r:r.get('trigger')!='release' and r.get('seq_position','1')=='1'); s=q.read_text(); import re; q.write_text(re.sub(r'seq_\w+=\d+\n','',s)); nr=Src(q)
mix=nr([ped]+[x for i,k in enumerate(ks) for x in ev(i,k)],10.2); tot=sum(nr([ped]+ev(i,k),10.2).astype(float) for i,k in enumerate(ks)); out['yamaha_pp09_one_variant_db']=round(rms(mix-tot,0,10.2)-rms(tot,0,10.2),1)
out['release_with_off_velocity']={k:{v:round(rms(Src(S[k])(e,1.1)-Src(S[k])(e,1.1,Path(f'build/ike_p2c/atk/{k}/{k}_norel.sfz')),.55,1.05),1) for v in (0,64,127) for e in [[(.05,'on',48,90),(.55,'off',48,v)]]} for k in ('knight','steinway','kawai')}
out['cc64_threshold']={n:{v:round(rms(Src(Path(p))(note(60,more=((0.,'cc',64,v),)),2.2),1.55,2.05),1) for v in (0,1,16,32,63,64)} for n,p in (('sfizz vsco_u',S['vsco_u']),('fluidsynth',"/usr/share/sounds/sf2/FluidR3_GM.sf2"))}
json.dump(out,open('build/ike_p2c/meas/diagnosis.json','w'),ensure_ascii=False,indent=1); print(json.dumps(out,ensure_ascii=False))
