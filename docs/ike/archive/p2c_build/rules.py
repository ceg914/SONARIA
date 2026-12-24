import json,sys
sys.path.insert(0,'docs/ike/tools'); import ike_rules, ike_piano_rules
from pathlib import Path
base=json.load(open('docs/ike/viola/composition_rules.json'))
D={i:json.load(open(f'docs/ike/{i}/research.json')) for i in('piano','grand_piano','upright_piano')}
L={c['id']:c['layer'] for d in D.values() for c in d['claims']}
F='그대로 둔다. 표시만 단다'
def R(id,topic,rule,enf,claims,act,nature,real,note='',**k):
    r=dict(id=id,topic=topic,rule=rule,enforcement=enf,layers=sorted({L[c] for c in claims}),claims=claims,ai_action=act,nature=nature,about='instrument',modes=dict(realistic=real,free=F),setting='solo',**k)
    if note:r['note']=note
    return r
def U(topic,why,claims,ask): return dict(topic=topic,enforcement='none',why=why,claims=claims,if_user_asks=ask)
P=[
R('PNO-R-01','음역','표준 88건 피아노는 A0(21)보다 낮거나 C8(108)보다 높은 음을 건반으로 낼 수 없다.','hard',['PNO-I-001','PNO-I-002'],'벗어난 음을 표시한다. 스스로 옥타브를 옮기지 않는다','impossible','칠 수 없는 음이라고 알리고 고치게 한다','건반이 더 많거나 적은 피아노를 사용자가 고르면 그 건반 수를 따른다',calculator='in_range'),
R('PNO-R-02','한 손의 음 수','한 손에 여섯 음이 넘게 놓이면 나누기, 펼치기, 음 빼기를 제안한다. 못 친다고 말하지 않는다.','advisory',['PNO-I-006'],'한 손에 놓인 음 수를 보이고 대안을 낸다','unconfirmed','제안만 한다','손가락 하나로 두 건반을 누르는 수도 있다. 음 수의 한계는 승인된 근거가 없다(PNO-I-006 보류)',calculator='one_hand'),
R('PNO-R-03','한 손의 폭','한 손이 동시에 눌러야 하는 가장 낮은 음과 가장 높은 음이 한 옥타브(반음 12개)보다 벌어지면 손 크기에 따라 닿지 않을 수 있다고 알린다.','conditional',['PNO-I-022'],'벌어진 폭을 보이고 두 손으로 나누기, 펼치기, 자리 바꾸기를 안으로 낸다','uncommon','조건을 알리고 경고한다','양 끝만 본다. 사이의 손가락이 닿는지는 판정하지 않는다. 경고가 없다고 치기 쉽다는 뜻은 아니다',calculator='one_hand'),
R('PNO-R-04','두 손으로 나누기','화음을 낮은 쪽과 높은 쪽으로 갈라 두 손이 저마다 다섯 음 이하, 한 옥타브 이하가 되는 자리가 있으면 그 나눔을 예로 보여 준다. 없으면 펼치기나 페달을 함께 제안한다.','advisory',['PNO-I-006','PNO-I-022'],'나눔을 예로만 보인다. 손을 스스로 정하지 않는다','unconfirmed','제안만 한다','손이 엇갈리거나 한 손이 비는 배치도 있다',calculator='split'),
R('PNO-R-05','먼 음 잇기','손이 닿지 않아 끊기는 음은 댐퍼 페달로 이어 볼 수 있다고 알린다.','advisory',['PNO-I-020','PNO-I-016'],'페달 자리를 제안한다. 스스로 넣지 않는다','musical','제안만 한다'),
R('PNO-R-06','페달과 화음 바뀜','댐퍼 페달을 밟은 채 화음이 바뀌면 앞 화음의 음이 함께 남는다고 표시한다. 갈아 밟기는 제안으로만 낸다.','advisory',['PNO-I-016','PNO-I-019'],'겹치는 자리와 남는 음을 보인다','musical','표시하고 갈아 밟기를 제안한다','일부러 겹치는 음악도 있다. 갈아 밟는 방법은 보류 주장(PNO-I-019)이라 제안에 그친다. 반 페달은 계산하지 않는다',calculator='pedal_clash'),
R('PNO-R-07','긴 음','친 음은 곧바로 줄어들기 시작하므로, 긴 음을 같은 크기로 이어 적었거나 음을 누른 채 크게 하라고 적었으면 알린다. 다시 치기나 트릴을 제안한다.','conditional',['PNO-I-014'],'초 단위 한계를 말하지 않는다','uncommon','조건을 알리고 경고한다','몇 초까지 들리는지는 승인된 값이 없다'),
R('PNO-R-08','낮은 음의 촘촘한 화음','낮은 음역에서 가까운 음을 여럿 겹치면 어둡고 무겁게 들릴 수 있다고 알린다.','advisory',['PNO-I-032'],'벌린 배치를 예로 보인다. 어느 음부터라고 숫자로 말하지 않는다','musical','제안만 한다','경계가 되는 음은 자료가 말하지 않는다'),
R('PNO-R-09','세기와 음색','센 음은 더 크고 더 밝다고 보고 벨로시티를 정한다. 음량만 키우는 자동화로 센 타건을 대신하지 않도록 제안한다.','advisory',['PNO-I-009'],'벨로시티와 음량을 나누어 제안한다','musical','제안만 한다','악보의 셈여림과 벨로시티 숫자를 잇는 승인된 표는 없다'),
R('PNO-R-10','레가토와 트릴','손가락으로 잇는 레가토는 다음 음을 칠 때까지 앞 음을 잡도록 길이를 제안하고, 손가락으로 이을 수 없는 곳은 PNO-R-05를 따른다. 트릴은 두 음을 번갈아 치는 것으로 적는다. 빠르기의 한계는 말하지 않는다.','advisory',['PNO-I-028','PNO-I-027'],'음 길이를 제안한다','musical','제안만 한다'),
]
PU=[U('이조','직접 말한 자료가 모자란다',['PNO-I-004'],'적은 음 그대로 낸다'),U('두 단과 손','근거가 모자란다',['PNO-I-005'],'보통의 표기라고 알리고 손을 단에 묶지 않는다'),U('9도','한 단체만 말한다',['PNO-I-023'],'The Orchestra: A User Manual의 말이라고 출처를 붙여 알린다'),U('이웃 손가락의 폭','한 단체만 말한다',['PNO-I-024'],'출처를 붙여 알리고 막지 않는다'),U('댐퍼 없는 높은 음','시작하는 건반이 자료마다 다르고 근거가 모자란다',['PNO-I-011'],'악기마다 다르다고 답한다'),U('높은 음의 감쇠','비백과 근거가 모자란다',['PNO-I-015'],'음원에서 잰 값은 음원의 값이라고 알린다'),U('스타카토의 길이','근거가 모자란다',['PNO-I-029'],'비율을 정해 주지 않는다'),U('손 자리 옮기기와 펼친 화음','근거가 모자란다',['PNO-I-030','PNO-I-031'],'흔한 방법으로 알리고 고치지 않는다'),U('다시 치는 깊이','근거가 모자란다',['PNO-I-033'],'그랜드와 업라이트의 규칙을 따로 본다')]
G=[
R('GPN-R-01','같은 음의 반복','같은 음의 빠른 반복은 보통 업라이트보다 치기 쉽다고 알린다. 1초에 몇 번이라는 숫자로 자르지 않는다.','advisory',['GPN-I-004','GPN-I-005'],'업라이트로 칠 때는 더 어려울 수 있다고 덧붙인다','musical','표시만 한다','14번이라는 숫자는 보류(GPN-I-006)'),
R('GPN-R-02','소스테누토 페달','가운데 페달로 이으려는 음은 페달을 밟는 순간 건반이 눌려 있어야 한다. 그 뒤에 친 음은 이 페달로 이어지지 않는다.','conditional',['GPN-I-008'],'페달보다 늦게 친 음을 표시한다','uncommon','조건을 알리고 경고한다','소스테누토 페달이 없는 그랜드도 있다. 이미 건반을 누르고 있던 음만 잡는다'),
R('GPN-R-03','왼쪽 페달','왼쪽 페달은 음색을 바꾸면서 대개 소리도 여리게 한다. 벨로시티를 낮추는 것과 같다고 보지 않는다.','advisory',['GPN-I-007'],'una corda와 tre corde 표기를 제안한다','musical','제안만 한다','음원이 CC67을 따르는지는 음원 결과를 본다'),
]
GU=[U('1초 14번','한 단체의 말이다',['GPN-I-006'],'출처를 붙여 알린다'),U('건반의 무게','자료가 갈린다',['GPN-I-012'],'모델마다 다르다고 답한다')]
V=[
R('UPN-R-01','같은 음의 반복','같은 음의 빠른 반복이 길게 이어지면 그랜드보다 느리고 덜 고를 수 있다고 알린다. 1초에 몇 번이라는 숫자로 자르지 않는다.','conditional',['UPN-I-004','UPN-I-003'],'반복을 줄이거나 두 음으로 나누는 안을 낸다','uncommon','조건을 알리고 경고한다','7번이라는 숫자는 보류(UPN-I-005)'),
R('UPN-R-02','가운데 페달','업라이트의 가운데 페달을 소스테누토로 여기지 않는다. 소스테누토가 필요한 곳은 그 페달이 있는 모델인지 확인하게 한다.','conditional',['UPN-I-009','UPN-I-010'],'악보에 소스테누토 페달이 있으면 댐퍼 페달이나 손가락으로 잡는 안을 낸다','uncommon','조건을 알리고 경고한다','소스테누토가 달린 업라이트도 있다'),
R('UPN-R-03','왼쪽 페달','보통의 업라이트에서 왼쪽 페달은 소리를 여리게 하는 데 쓴다. 그랜드의 우나 코르다와 같은 음색 변화가 있다고도 없다고도 단정하지 않는다. 그랜드처럼 움직이는 모델인지는 사용자가 알려 주면 따른다.','advisory',['UPN-I-007'],'여리게 하는 제안에 그친다','musical','제안만 한다','음색이 거의 그대로라는 말은 보류(UPN-I-008)'),
]
VU=[U('1초 7번','한 단체의 말이다',['UPN-I-005'],'출처를 붙여 알린다'),U('다시 치는 깊이','추론뿐이다',['UPN-I-006'],'모른다고 답한다'),U('왼쪽 페달과 음색','근거가 모자란다',['UPN-I-008'],'모델마다 다르다고 답한다'),U('연주자에게 들리는 소리','한 단체의 말이다',['UPN-I-015'],'출처를 붙여 알린다')]
for i,rs,un,pid in(('piano',P,PU,'profile.piano.common'),('grand_piano',G,GU,'profile.grand_piano.modern_acoustic'),('upright_piano',V,VU,'profile.upright_piano.modern_acoustic')):
    o={**{k:base[k] for k in('schema','date','status','levels','nature','about','modes')},'instrument':i,'profile_id':pid,'patch':None,
     'settings':{'solo':'한 사람이 두 손으로 치는 것'},'defaults':{'application_first':f'배포 데이터({i}_approved.json)의 application이 이 규칙보다 먼저다. 다만 polyphony 칸은 예외다: 음 수의 한계가 보류라는 뜻이지 피아노가 단선율 악기라는 뜻이 아니다','pitch':'음은 모두 나는 음(MIDI 번호)이다','hands':'손 크기와 숙련도에 달린 것은 막지 않는다'},'rules':rs,'unconfirmed':un}
    if i!='piano':o['extends']='docs/ike/piano/composition_rules.json'
    pf=Path(f'build/ike_p2c/patch_rules_{i}.json')
    if pf.exists():o['patch_rules']=json.load(open(pf))
    json.dump(o,open(f'docs/ike/{i}/composition_rules.json','w'),ensure_ascii=False,indent=1)
    print(i,len(rs),len(un),ike_rules.check_rules(o,D[i]))
