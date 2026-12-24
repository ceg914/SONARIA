import json,shutil
from pathlib import Path
M=Path('build/ike_p2c/meas'); dump=lambda o,f:json.dump(o,open(f,'w'),ensure_ascii=False,indent=1)
G={'steinway':('Grand Piano, Steinway B','grand_piano','VCSL','CC0-1.0'),'kawai':('Grand Piano, Kawai','grand_piano','VCSL','CC0-1.0'),'knight':('Upright Piano, Knight','upright_piano','VCSL','CC0-1.0'),'yamaha_u':('Upright Piano, Yamaha','upright_piano','VCSL','CC0-1.0'),'vsco_u':('UprightPiano','upright_piano','VSCO 2 CE','CC0-1.0'),
 'fluidr3':('FluidR3 GM 프리셋 0','piano','FluidR3_GM.sf2','MIT'),'timgm':('TimGM6mb 프리셋 0','piano','TimGM6mb.sf2','GPL-2'),'musescore':('MuseScore_General_Lite 프리셋 0','piano','sf3','MIT')}
for i in('piano','grand_piano','upright_piano'): Path(f'docs/ike/{i}/patch').mkdir(exist_ok=True)
T=[]
for n,(name,i,lib,lic) in G.items():
    o=f'docs/ike/{i}/patch'
    row=dict(id=n,name=name,kind={'grand_piano':'그랜드','upright_piano':'업라이트','piano':'일반(파일이 종류를 확실히 밝히지 않음)'}[i],library=lib,license=lic)
    if (M/f'{n}.json').exists():
        shutil.copy(M/f'{n}.json',f'{o}/{n}_pf_pe.json'); r=json.load(open(M/f'{n}.json')); row['pf_pe']={**{k:v['result'] for k,v in r['file_checks'].items() if isinstance(v,dict) and 'result' in v},**{k:v['result'] for k,v in r['render_checks'].items() if isinstance(v,dict) and 'result' in v}}
        row['measured_in']=[f'{o}/{n}_pf_pe.json']
    f=M/f'pp_{n}.json'
    if f.exists():
        shutil.copy(f,f'{o}/{n}_pp.json'); r=json.load(open(f)); row['pp']={k:v['result'] for k,v in r['tests'].items()}; row.setdefault('measured_in',[]).append(f'{o}/{n}_pp.json')
        pp=row['pp']; row['features']={'서스테인(CC64)':pp['PP-01'] if pp['PP-02']=='지원' else '부분','반 페달':{'켜고 끄기':'없음(켜고 끄기만)','연속':'부분(샘플이 세 단계로 바뀜)'}[pp['PP-03']],'소스테누토(CC66)':pp['PP-04'],'소프트(CC67)':pp['PP-05'],'페달을 밟을 때의 공명':'페달 소음 녹음만' if n=='knight' else '있음(따로 녹음한 페달 샘플)' if n=='steinway' else pp['PP-06'],'릴리스 샘플':'없음(영역 없음)' if n in('vsco_u','fluidr3','timgm','musescore') else '작게 있음(-60 dBFS 아래라 문턱으로는 없음)','댐퍼 없는 높은 음':'101번부터 비슷하게 남음' if n=='knight' else '없음(모두 멈춤)','세기에 따른 음색':pp['PP-10'],'반복음(페달)':pp['PP-11']}
    else: row['pp']='미검증(30분 안에 끝나지 않음)'; row['features']='미검증'
    T.append(row)
shutil.copy(M/'diagnosis.json','docs/ike/piano/patch/diagnosis.json')
dump(dict(schema='ike.piano_patch_support.v1',date='2026-12-24',status='측정값. 청취는 부분 실시(listening_results.json)',note='실제 피아노에 페달이 있다는 말과 음원이 그 페달을 따른다는 말은 다르다. 이 표는 음원의 말이다. 문턱은 재기 전에 정했다(IKE_P2C_PIANO_PLAN.md 3장)',
 engine={'sfizz 1.2.3':'CC64가 1만 되어도 음을 잇고 0에서만 뗀다','fluidsynth 2.3.4':'CC64가 64부터 음을 잇는다','공통':'건반을 떼는 세기는 릴리스 소리에 영향이 없었다'},patches=T),'docs/ike/piano/patch_support.json')
def PR(id,topic,rule,act,note): return dict(id=id,topic=topic,rule=rule,enforcement='advisory',layers=['engine','patch'],claims=[],ai_action=act,nature='sound',about='patch',modes=dict(realistic='표시만 한다. 실제 악기의 한계라고 말하지 않는다',free='막지 않는다. 표시만 한다'),setting='solo',note=note)
dump(dict(patch='VCSL Steinway B, Kawai',kind='음원의 이야기. 실제 그랜드의 규칙과 섞지 않는다',measured_in='docs/ike/grand_piano/patch',rules=[
 PR('GPE-R-01','소프트 페달','두 그랜드 음원은 CC67을 받아도 소리가 바뀌지 않는다.','왼쪽 페달을 적으면 이 음원에서는 들리지 않는다고 알리고 벨로시티를 낮추는 안을 낸다','CC67=0과 127의 렌더가 비트까지 같다'),
 PR('GPE-R-02','페달의 크기','Steinway B는 CC64가 65를 넘으면 페달을 밟은 채 녹음한 다른 샘플로 바뀌어 2~9 dB 커진다.','페달을 밟는 자리에서 크기가 달라질 수 있다고 알린다','네 건반(36·48·60·72)에서 잼'),
 PR('GPE-R-03','Kawai의 낮은 음','Kawai는 21~23번이 반음 가까이 낮고 47~49번이 약 22센트 낮다.','이 자리를 쓰면 다른 음원을 제안한다. 음높이를 스스로 고치지 않는다','청취 전'),
 PR('GPE-R-04','Steinway의 높은 음','Steinway B는 91번과 92번의 크기가 7.57 dB 다르다.','이 자리의 선율에 표시만 한다','velocity 100')]),'build/ike_p2c/patch_rules_grand_piano.json')
dump(dict(patch='VCSL Knight·Yamaha, VSCO 2 CE UprightPiano',kind='음원의 이야기. 실제 업라이트의 규칙과 섞지 않는다',measured_in='docs/ike/upright_piano/patch',rules=[
 PR('UPE-R-01','왼쪽 페달과 가운데 페달','세 업라이트 음원은 CC67을 받아도 소리가 바뀌지 않는다. CC66은 소스테누토로 움직인다. 업라이트의 머플러 페달이 아니다.','머플러 소리를 원하면 이 음원에는 없다고 알린다','CC66은 엔진이 하는 일이다'),
 PR('UPE-R-02','조율','Knight는 23~44번 가운데 12개 건반이 21~45센트 낮고 Yamaha는 40·42·44·45번이 약 20센트 낮다. Yamaha 21~27번은 두 방법의 값이 어긋나 음높이를 정하지 못했다.','이 자리에서 음이 어긋나 들릴 수 있다고 알린다','청취 전'),
 PR('UPE-R-03','세기','VSCO 65번은 세게 쳐도 3.62 dB 작아지는 곳이 있고, 98번과 99번은 11.26 dB 다르다. Yamaha 105번은 속도층이 바뀌는 곳에서 8.29 dB 뛴다.','점점 세게 하는 자리와 높은 선율에 표시만 한다','청취 전')]),'build/ike_p2c/patch_rules_upright_piano.json')
for t in T: print(t['id'],t['features'] if isinstance(t['features'],str) else list(t['features'].values()),{k:v for k,v in t.get('pf_pe',{}).items() if v in('FAIL','WARN')})
