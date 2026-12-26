# 계획 7장의 표로 녹음마다 음높이를 판정한다. 두 방법(PE-02의 계산, 3판의 YIN)과 홀수 배음 검사.
import json,sys,glob
from pathlib import Path
sys.path.insert(0,'docs/ike/tools'); import ike_patch_probe as p, ike_pitch as q, soundfile as sf, numpy as np
from ike_pitch_recordings import windows
mid=lambda s:int(s) if str(s).lstrip('-').isdigit() else p.note_to_midi(str(s))
yin=p.estimate_f0
oc={(r['patch'],r['sample']):r for r in json.load(open('build/ike_bass/patch/octave.json'))['rows']}
def judge(a,b,o,n,per):
    if n<.3 or per<12: return '미확인: 쓸 구간이 짧음'
    if a is None or b is None: return '미확인: 계산되지 않음'
    fa,fb=abs(a)>600,abs(b)>600
    if fa!=fb: return '미확인: 추정기 하나가 옥타브쯤 벗어남' if o and o['odd_vs_even_db']>-30 and o['half_vs_whole_db']<-30 else '미확인: 두 방법이 어긋남'
    if abs(a-b)>20: return '미확인: 두 방법이 어긋남'
    if fa: return '미확인: 두 방법이 함께 600센트 넘게 벗어남(계획의 표에 없던 경우)'
    return 'PASS' if abs(a)<=20 else 'WARN' if abs(a)<=35 else 'FAIL'
out={}
for f in [*sorted(glob.glob('/home/user/samples/vsco2ce/Contrabass*.sfz')),*sorted(glob.glob('build/ike_bass/sso/*/*.sfz'))]:
    f=Path(f)
    if f.stem in('Contrabass-KS','ContrabassSusVB-Quiet'): continue
    rows=[]
    for wav,c,tune in sorted({(r['_wav'],r['_center'],float(r.get('tune',0) or 0)) for r in p.static_checks(f)['_regions']}):
        c=mid(c); x,sr=sf.read(wav,always_2d=True); seg=windows(x,sr)['pe02']; r=q.estimate(seg,sr); a=None if not r else round(q.cents(r['hz'],c)+tune,1)
        try: h=yin(seg,sr); h=h if isinstance(h,(int,float,np.floating)) else h[0]; b=round(q.cents(float(h),c)+tune,1)
        except Exception as e: b=None
        o=next((v for (pp,s),v in oc.items() if pp==f.name and s.split('/')[-1]==Path(wav).name),None); n=len(seg)/sr
        rows.append(dict(sample=Path(wav).name,note=c,seconds_used=round(n,2),pe02_cents=a,yin_cents=b,odd_vs_even_db=o and o['odd_vs_even_db'],half_vs_whole_db=o and o['half_vs_whole_db'],verdict=judge(a,b,o,n,n*440*2**((c-69)/12))))
    t={}
    for r in rows: t[r['verdict'].split(':')[0]]=t.get(r['verdict'].split(':')[0],0)+1
    out[f.stem]=dict(recordings=len(rows),counts=t,rows=rows); print(f.stem,len(rows),t,{k:[(r["note"],r["pe02_cents"],r["yin_cents"]) for r in rows if r["verdict"].startswith(k)][:9] for k in t if k!="PASS"})
json.dump(dict(schema='ike.pitch_judge.v1',note='계획 7장의 표. 녹음과 SFZ의 tune만 본다. 미확인은 조율 불량이라는 뜻이 아니다',patches=out),open('build/ike_bass/patch/pitch_judge.json','w'),ensure_ascii=False,indent=1)
