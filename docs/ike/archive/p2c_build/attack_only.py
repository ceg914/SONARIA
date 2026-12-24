# CC64=0에서 건반을 누를 때 나는 영역만 남긴 임시 패치(계획 3장). 원본 폴더는 건드리지 않는다.
import sys; sys.path.insert(0,'docs/ike/tools'); from ike_patch_probe import parse_sfz; from pathlib import Path
def attack(r): return r.get('trigger','attack')=='attack' and not any(k.startswith(('on_locc','on_hicc')) for k in r) and int(float(r.get('locc64',0)))==0
def write(src,out,keep):
    R,_=parse_sfz(src); d=out.parent; d.mkdir(parents=True,exist_ok=True)
    for q in src.parent.iterdir():
        if q.is_dir() and q.name!='.git' and not (d/q.name).exists(): (d/q.name).symlink_to(q.resolve())
    L=[]
    for r in R:
        if keep(r): L.append('<region>\n'+'\n'.join(f'{k}={v}' for k,v in r.items() if k[0]!='_' and k not in('sample','default_path','locc64','hicc64','group_label'))+'\nsample='+(r['_default_path']+r['sample']).replace('\\','/'))
    out.write_text('\n'.join(L)+'\n'); return len(R),len(L)
S={'steinway':'vcsl/Chordophones/Zithers/Grand Piano, Steinway B.sfz','kawai':'vcsl/Chordophones/Zithers/Grand Piano, Kawai.sfz','knight':'vcsl/Chordophones/Zithers/Upright Piano, Knight.sfz','yamaha_u':'vcsl/Chordophones/Zithers/Upright Piano, Yamaha.sfz','vsco_u':'vsco/UprightPiano.sfz'}
S={k:Path('/home/user/samples_src')/v for k,v in S.items()}
if __name__=='__main__':
    for k,p in S.items(): print(k,write(p,Path(f'build/ike_p2c/atk/{k}/{k}_attack.sfz').resolve(),attack))
