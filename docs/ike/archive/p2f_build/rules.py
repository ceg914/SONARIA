# 음원 주장, 악기 규칙, 음원 규칙, 공통 후보, 동시 발음 상태를 만든다(P2-F)
import json,copy
from pathlib import Path
D='2026-12-26'; B=Path('docs/ike/double_bass'); T=json.load(open('docs/ike/cello/composition_rules.json'))
C={c['id']:c for c in json.load(open(B/'research.json'))['claims']}; I=lambda *a:[f'DBS-I-{x:03}' for x in a]
VS='build 안의 사본'
rows=[
('patch','Contrabass-KS.sfz의 연주 건반은 24~60번이고 입력한 번호가 나는 음이다. 84~88번은 음이 아니라 주법을 고르는 키스위치다. 84번이 지속음(처음 상태), 85번이 비브라토라고 적힌 지속음, 86번이 트레몰로, 87번이 스피카토, 88번이 피치카토다.',['vsco_ks.json'],'실제 악기의 음역이 아니다'),
('patch','VSCO의 독주 콘트라베이스에는 24~27번(C1~E♭1)의 소리가 들어 있다. 익스텐션이 없는 표준 4현에는 없는 음이다(DBS-I-004). 익스텐션을 단 악기를 녹음했는지, 다른 녹음을 옮긴 것인지는 파일에 적혀 있지 않다.',['vsco_ks.json','pitch_judge.json'],'소리가 난다고 표준 악기로 연주할 수 있는 것이 아니다'),
('patch','VSCO의 다섯 주법에 루프가 없다. 세기 층은 둘이고 경계는 velocity 62와 63 사이다. 같은 음의 변주는 스피카토와 피치카토에만 둘씩 있고 무작위로 고른다.',['vsco_ks.json','gap_Spic.json','gap_Pizz.json'],'변주를 고르는 빈틈에서 무음이 된 일은 시험한 범위에서 0번이다'),
('patch','VSCO에서 비브라토라고 적힌 지속음 녹음 26개 가운데 계산으로 비브라토가 잡힌 것은 1개다. 16개는 없음, 9개는 불명이다.',['vib_SusVB.json'],'계산의 기준이다. 귀로 들은 결과가 아니다'),
('patch','Sonatina의 더블베이스는 독주 지속음·피치카토, 합주 지속음·피치카토·트레몰로다. 지속음과 트레몰로에는 루프가 있고 피치카토는 녹음 둘을 번갈아 쓴다. 라이선스는 CC Sampling Plus 1.0이다.',['BassSoloSustain.json','BassSoloPizzicato.json','BassesSustain.json','BassesPizzicato.json','BassesTremolo.json'],'VSCO와 라이선스가 다르다. 제품에 넣을지는 정해지지 않았다'),
('patch','Sonatina 합주 피치카토의 둘째 변주(rr2) 녹음 13개는 모두 적힌 음보다 52~147센트 높게 나왔다. 10개는 94센트를 넘어 반음에 가깝다. 첫째 변주에서 35센트를 넘은 것은 1개다.',['pitch_judge.json'],'두 계산법이 서로 맞았다. 원본 SFZ의 기준 음 번호를 그대로 쓴 값이다. 귀로 확인하지 않았다'),
('engine','VSCO의 두 지속음은 velocity 100에서 평균율과 6센트 안이다.',['vsco_ks.json'],'28번과 40번의 녹음 하나씩은 두 계산법이 어긋나 녹음 단위로는 미확인이다'),
('engine','VSCO 트레몰로·스피카토·피치카토에는 20센트 넘게 어긋난 자리가 있다. 트레몰로는 54~57번이 96~99센트 낮다. 피치카토 36번은 39.5센트, 스피카토 30번은 48.5센트 낮다.',['vsco_ks.json','pitch_judge.json'],'velocity 100의 값이다. 트레몰로의 28·30~32번처럼 계산법이 어긋나거나 함께 옥타브쯤 벗어난 자리는 조율이 틀렸다고 하지 않고 미확인으로 둔다'),
('engine','VSCO 지속음은 계속 눌러도 8.0~15.2초, 트레몰로는 6.3~8.6초 뒤 소리가 끝난다. 26·42·57번에서 쟀고 낮은 건반이 더 길다.',['vsco_ks.json','bp_SusNV.json','bp_SusVB.json','bp_Trem.json'],'녹음의 길이다. 한 활의 길이가 아니다'),
('engine','VSCO에서 세게 칠수록 작아지는 자리가 있다. 비브라토 없는 지속음은 세기 층이 바뀔 때 가장 크게 9.62 dB, 피치카토는 5.88 dB, 스피카토는 3.09 dB 작아진다.',['vsco_ks.json'],'명세가 고른 세 건반의 값이다'),
('engine','VSCO의 이웃한 건반 크기 차는 velocity 100에서 최대 지속음 10.1 dB(42~43번), 비브라토 지속음 11.3 dB(46~47번), 트레몰로 15.1 dB(41~42번), 스피카토 12.7 dB(42~43번), 피치카토 12.5 dB(36~37번)다.',['vsco_ks.json'],'소리의 크기를 계산한 값이다. 거슬리는지는 들어 봐야 안다'),
('engine','VSCO 지속음은 누르는 동안 CC11과 CC7로 크기만 바뀐다(127에서 40으로 20.1 dB). CC1은 반응이 없다. 두 음을 겹쳐도 레가토로 이어지지 않는다.',['bp_SusNV.json','bp_SusVB.json'],'sfizz에서 쟀다'),
('engine','VSCO의 발음 시작은 velocity 100에서 주법마다 중앙값 5.5~8.8 ms다. 가장 늦은 것은 트레몰로의 88.6 ms다.',['vsco_ks.json'],'가장 큰 값의 -20 dB에 닿는 때다'),
('engine','VSCO 지속음과 트레몰로는 같은 음을 되풀이하면 같은 파형이 나온다. 125 ms 간격의 반복은 모두 소리가 났다.',['vsco_ks.json'],'실제 연주자가 그 빠르기로 켤 수 있다는 뜻이 아니다'),
('engine','Sonatina 독주·합주 지속음은 누르는 동안 소리가 이어진다. 세기와 CC11, CC7, CC1은 크기만 바꾸고 음색은 그대로다. 독주 지속음의 26~28번은 35센트쯤 높다.',['bp_BassSoloSustain.json','bp_BassesSustain.json','BassSoloSustain.json'],'26~28번은 27번 녹음 하나를 옮겨 쓴다'),
('engine','GM 음원의 43번(Contrabass)은 FluidR3와 TimGM6mb 모두 누르는 동안 소리가 이어지고 세기를 바꿔도 음색이 그대로다. FluidR3는 58번부터 소리가 없다.',['bp_FluidR3_GM.json','bp_TimGM6mb.json','info_FluidR3_GM.json','info_TimGM6mb.json'],'비교용이다. 측정한 28~60번 안에서 하는 말이다'),
]
n=dict(patch=0,engine=0); P=[]
for lay,st,fs,lim in rows:
    n[lay]+=1; assert all((B/'patch'/f).exists() for f in fs),fs; P.append(dict(id=f"DBS-{'P' if lay=='patch' else 'E'}-{n[lay]:03}",layer=lay,statement=st,measured_in=fs,limits=lim))
json.dump(dict(schema='ike.patch_claims.v1',date=D,status='측정값. 청취는 아직 하지 않음',note='음원의 이야기다. 악기 지식의 근거로 쓰지 않는다',license=dict(vsco='CC0 1.0',sonatina='CC Sampling Plus 1.0',fluidr3='MIT',timgm='GPL-2'),sources=dict(vsco='6dd651d (SFZ 브랜치)',sonatina='825e240',gm='Debian fluid-soundfont-gm, timgm6mb-soundfont'),results=sorted(p.name for p in (B/'patch').glob('*.json') if p.name!='patch_claims.json'),claims=P),open(B/'patch/patch_claims.json','w'),ensure_ascii=False,indent=1)
SH='표시만 한다'; FR='그대로 둔다. 표시만 단다'; Q='고치지 않고 안을 낸다'
R=[
('최저음','표준 조율의 4현 더블베이스는 E1(28)보다 낮은 음을 낼 수 없다.','hard',I(4,1),'벗어난 음을 표시하고 익스텐션이나 5현을 쓰는지 묻는다. 스스로 옥타브를 옮기지 않는다','impossible','연주할 수 없는 음이라고 알리고 고치게 한다','both','익스텐션, 5현, 독주 조율, 스코르다투라를 고르면 적용하지 않는다','range_low'),
('익스텐션','C1~E♭1(24~27)은 저음 C 익스텐션이 있는 악기의 음이라고 알린다. 모든 연주자에게 있다고 여기지 않는다.','conditional',I(15,16),'익스텐션이 있는지 묻는다. 없을 때를 위한 대신할 음을 함께 적자고 제안한다','uncommon','조건을 보이고 경고한다','both','5현도 이 음 가운데 일부를 낼 수 있지만 다섯째 줄의 음은 보류다(DBS-I-019)','range_low'),
('기보와 소리','낮은음자리표의 관현악 파트는 나는 음보다 한 옥타브 높게 적는다. 테너나 높은음자리표에서는 한 옥타브 낮게 나는지 악보에 밝힌다.','conditional',I(3,9),'악보로 내보낼 때 12반음을 더해 적는다. 테너·높은음자리표를 쓰면 어느 쪽인지 묻는다','notation','악보에 그대로 적용하고 자리표가 다르면 확인을 받는다','both','데이터의 음은 나는 음이다. MIDI로 낼 때는 옮기지 않는다','written'),
('현 배정과 겹음','함께 울릴 음을 서로 다른 줄에 하나씩 놓는 배치를 찾는다. 낮은 음부터 첫째 음이 E1(28), 둘째 음이 A1(33), 셋째 음이 D2(38), 넷째 음이 G2(43)보다 낮으면 놓을 배치가 없다고 알리고 근거가 보류 상태라고 함께 적는다.','advisory',I(24,1),'나누기(divisi), 펼치기, 음 바꾸기를 안으로 낸다. 음을 고치지 않는다','unconfirmed',SH,'solo','배치가 있다는 것은 줄이 모자라지 않다는 뜻뿐이다. 손이 닿는지, 활로 함께 그을 수 있는지는 말하지 않는다','chord_ok'),
('한 사람의 겹음','한 사람이 켤 겹음에는 개방현이 하나 끼는 음을 권한다. 개방현이 없으면 까다롭다고 표시한다.','advisory',I(23,26),'개방현이 끼는 자리로 바꾸거나 나누는 안을 낸다','uncommon',SH,'solo','개방현이 꼭 있어야 하는지는 자료가 갈린다. 안 된다고 말하지 않는다',None),
('합주의 화음','합주 파트의 화음은 divisi로 나누어 적자고 제안한다. 한 사람이 켜는 세 음과 네 음 화음은 합주 악구에서 피한다고 알린다.','advisory',I(28,43),'파트를 나누는 안을 낸다','uncommon',SH,'section',None,None),
('높은 음','G4(67)보다 높은 음에는 음역 표의 끝을 넘는다고 표시한다. 연주할 수 없다고 말하지 않는다.','advisory',I(5),'누가 연주하는지 묻는다. 하모닉스로 낼 음인지도 묻는다','uncommon',SH,'both','관현악에서 권하는 위끝(DBS-I-006)과 독주의 위끝(DBS-I-007)은 보류다',None),
('자리표','낮은음자리표를 기본으로 하고 높은 음역에는 테너나 높은음자리표를 제안한다.','advisory',I(8,9),'자리표를 바꾸면 옥타브를 어떻게 읽는지 함께 적는다','notation',SH,'both',None,None),
('왼손의 폭','낮은 포지션에서 이어지는 음이 장2도 넘게 벌어지면 손의 자리나 줄을 옮겨야 할 수 있다고 알린다.','advisory',I(30,31),'계산으로 막지 않는다. 옮길 시간이 있는지 연주자에게 물어보라고 권한다','uncommon',SH,'solo','장2도는 첫째~넷째 손가락의 폭이다. 엄지 포지션과 높은 자리에는 적용하지 않는다. 옮기는 데 드는 시간은 자료가 없다',None),
('빠른 악구','빠른 악구는 또렷하게 들리기 어렵다고 알린다. 빠르기의 한계 숫자는 말하지 않는다.','advisory',I(35),'단순하게 만들거나 첼로에 맡기고 주요 음만 겹치는 안을 낸다','uncommon',SH,'both','뛰어난 연주자는 빠른 악구를 할 수 있다고 TOR이 함께 적는다',None),
('이음줄','긴 이음줄은 한 활에 들어가는지 빠르기와 셈여림을 보고 확인하라고 알린다. 활이 짧아 활을 더 자주 바꾼다.','advisory',I(46,45,44),'이음줄을 나누는 안을 낸다. 몇 초까지라고 말하지 않는다','uncommon',SH,'both',None,None),
('활 방향','센 박에는 내림활, 여린박에는 올림활을 제안한다.','advisory',I(53),'악보에 활 표시를 넣을지 묻는다','musical',SH,'both','흔한 쓰임이다. 지켜야 하는 것이 아니다',None),
('하모닉스','자연 하모닉스는 개방현보다 12, 19, 24, 28반음 높은 음이다. 관현악에서는 인공 하모닉스를 피하자고 알린다.','advisory',I(72,73,75,76),'자연 하모닉스로 낼 수 있는 음을 보여 준다. 인공 하모닉스는 독주에서만 제안한다','uncommon',SH,'both','다섯째 배음보다 높은 배음은 근거가 보류다(DBS-I-074)','harmonics'),
('약음기','약음기를 달고 떼는 자리에 쉬는 시간이 있는지 살핀다.','advisory',I(78,77),'앞뒤에 쉴 자리가 없으면 표시한다. 몇 초인지는 자료마다 다르다고 알린다','notation',SH,'both','Hugill은 5초쯤, TOR은 달 때 4초와 뗄 때 2초를 적는다',None),
('기본 주법','관현악에서는 활을, 재즈에서는 피치카토를 기본으로 제안한다.','advisory',I(63,47),'양식을 모르면 묻는다. 적어 둔 주법은 바꾸지 않는다','musical',SH,'both',None,None),
('글리산도','두 음이 한 줄에 놓일 수 있으면 이어서 미끄러질 줄이 있다고 알린다. 그런 줄이 없으면 이 음들은 한 줄에서 이어지지 않는다고 표시한다.','advisory',I(68,1),'시작 음, 끝 음, 빠르기를 적자고 제안한다','uncommon',SH,'both','줄이 있다는 것만 본다. 손이 그 거리를 갈 수 있는지는 말하지 않는다. 줄이 없다는 판단은 개방현의 음에서 계산한 것이다','gliss_strings'),
('겹치기','첼로와 겹칠 때 한 옥타브 아래를 제안한다.','advisory',I(40),'같은 옥타브로 둘지 묻는다','musical',SH,'section',None,None),
('독주 조율과 5현','독주 조율이나 5현은 사용자가 고를 때만 쓴다. 독주 조율이면 개방현을 온음 올려 계산한다.','conditional',I(20,18),'관현악 파트에는 표준 조율을 쓴다. 5현의 다섯째 줄 음은 사용자에게 묻는다','uncommon','조건을 보이고 확인을 받는다','both','독주 조율에는 보통 가는 줄을 쓴다(DBS-I-021). 연주 도중에 바꾸는 것이 아니다','variant'),
]
rules=[]
for k,(t,r,en,cl,ai,na,re_,se,no,ca) in enumerate(R):
    assert all(c in C for c in cl) and (en!='hard' or all(C[c]['verdict']=='approved' for c in cl)),cl
    assert na not in('musical','unconfirmed') or en=='advisory'
    x=dict(id=f'DBS-R-{k+1:02}',topic=t,rule=r,enforcement=en,layers=sorted({C[c]['layer'] for c in cl}),claims=cl,ai_action=ai,nature=na,about='instrument',modes=dict(realistic=re_,free=FR),setting=se)
    if no: x['note']=no
    if ca: x['calculator']=ca
    rules.append(x)
PR=[
('소리 나는 건반','VSCO Contrabass-KS는 24~60번에서만 소리가 나고 84~88번은 주법을 고른다.',['P-001'],'61번부터는 이 음원에서 소리가 나지 않는다고 알린다. 84~88번을 음으로 쓰지 않게 알린다','실제 악기의 음역 표는 G4(67)까지 적는다(DBS-I-005)'),
('표준 악기에 없는 음','24~27번은 음원에서 소리가 나도 익스텐션이 없는 표준 4현에는 없는 음이라고 표시한다.',['P-002'],'소리가 난다고 연주할 수 있다고 말하지 않는다',None),
('긴 음','VSCO의 지속음은 8~15초, 트레몰로는 6~9초쯤에서 소리가 끝난다. 더 길면 끝까지 이어지지 않는다고 알린다.',['E-003','P-003'],'음을 다시 시작하거나 루프가 있는 음원을 쓰는 안을 낸다','한 활의 길이가 아니다. 세 건반의 값이다'),
('음높이','VSCO 트레몰로 54~57번은 반음쯤 낮게 나온다고 표시한다. 스피카토 30번과 피치카토 36번 근처도 35센트 넘게 낮다.',['E-002'],'다른 악기와 겹치면 어긋나 들릴 수 있다고 알린다. 음높이를 스스로 고치지 않는다','귀로 확인하지 않았다. 지속음에는 이 문제가 없다(DBS-E-001)'),
('합주 피치카토의 변주','Sonatina 합주 피치카토는 번갈아 나오는 둘째 녹음이 반음 가까이 높다고 표시한다.',['P-006'],'같은 음을 되풀이해도 음높이가 바뀔 수 있다고 알린다. 음원 파일은 고치지 않는다','귀로 확인하지 않았다'),
('고르지 않은 크기','VSCO는 이웃한 건반의 크기가 10 dB 넘게 달라지는 자리가 다섯 주법에 모두 있다고 알린다.',['E-005'],'선율이 그 자리를 지나면 velocity를 고치는 안을 낸다','가장 큰 자리는 주법마다 다르다'),
('세기의 경계','VSCO는 velocity 62에서 63으로 넘어갈 때 오히려 작아지는 건반이 있다고 알린다.',['E-004','P-003'],'크레셴도가 그 경계를 지나면 표시한다','잰 건반은 셋뿐이다'),
('반복음','VSCO 지속음과 트레몰로는 되풀이하면 같은 녹음이 나온다. 스피카토와 피치카토는 두 녹음에서 무작위로 고른다.',['E-008','P-003'],'지속음을 빠르게 되풀이하면 기계처럼 들릴 수 있다고 알린다',None),
('비브라토','VSCO의 85번은 이름이 비브라토지만 대부분의 녹음에서 비브라토가 계산되지 않았다고 알린다.',['P-004'],'비브라토가 꼭 필요하면 들어 보고 고르라고 권한다','귀로 확인하지 않았다'),
('크기 조절과 이음','VSCO에서 한 음 안의 크레셴도는 CC11로 크기만 바뀐다. CC1은 듣지 않고 레가토로 이어지지도 않는다.',['E-006'],'이음줄은 악보에 남기고 이 음원으로는 이어지지 않는다고 알린다',None),
]
pid={p['id']:p for p in P}
d={k:copy.deepcopy(T[k]) for k in('schema','levels','nature','about','modes','settings')}
d.update(instrument='double_bass',profile_id='profile.double_bass.orchestral_4_string',patch=None,date=D,status=T['status'],rev=1,defaults=dict(application_first='배포 데이터(double_bass_approved.json)의 application이 이 규칙보다 먼저다',pitch='규칙의 음은 모두 나는 음(MIDI 번호)이다. 적는 음은 12반음 높다',instrument='표준 조율의 관현악 4현. 익스텐션, 5현, 독주 조율은 사용자가 고를 때만 쓴다'),rules=rules,
 unconfirmed=[dict(topic=t,enforcement='none',why=w,claims=I(*c),if_user_asks=q) for t,w,c,q in[
 ('떨어진 줄의 겹음','이웃한 줄이어야 한다는 말의 근거가 모자란다',[25],'어려울 것이라고 출처를 붙여 알리고 막지 않는다'),
 ('옥타브 겹음','직접 말한 자료가 모자란다',[27],'확인되지 않았다고 답한다'),
 ('세 음이 동시에 울리는지','직접 말한 자료가 모자란다',[29],'확인되지 않았다고 답한다. 합주라면 나누는 안을 낸다'),
 ('권하는 위끝','관현악과 독주에서 권하는 위끝의 근거가 모자란다',[6,7],'정해 말하지 않고 음역 표의 끝만 알린다'),
 ('높은 자리의 도약','거리와 시간을 적은 자료가 없다',[34],'확인되지 않았다고 답한다'),
 ('개방현 비브라토와 개방현 피하기','자료가 갈리거나 이 악기를 직접 말하지 않는다',[66,67],'갈린다고 답하고 출처를 댄다'),
 ('피치카토와 활 사이의 전환 시간','이 악기를 직접 말한 자료가 모자란다',[62],'숫자를 말하지 않는다'),
 ('재즈의 워킹, 슬랩, 앰프','백과 말고 다른 자료가 모자란다',[64],'위키백과의 말이라고 알린다'),
 ('5현의 가장 낮은 줄','B0와 C1로 갈린다',[19],'어느 조율인지 묻는다'),
 ('다섯째 배음보다 높은 하모닉스','근거가 한 단체뿐이다',[74],'TOR의 말이라고 알린다')]],
 patch_rules=dict(patch='VSCO 2 CE Contrabass-KS, Sonatina Basses Pizzicato',kind='음원의 이야기. VSCO는 독주 녹음, Sonatina Basses는 합주 녹음이다',measured_in='docs/ike/double_bass/patch',rules=[dict(id=f'DBP-R-{k+1:02}',topic=t,rule=r,enforcement='advisory',layers=sorted({pid[f'DBS-{c}']['layer'] for c in cl}),claims=[f'DBS-{c}' for c in cl],ai_action=a,nature='sound',about='patch',modes=dict(realistic='표시만 한다. 실제 악기의 한계라고 말하지 않는다',free='막지 않는다. 표시만 한다'),setting='section' if 'Sonatina' in r else 'solo',**({'note':no} if no else {})) for k,(t,r,cl,a,no) in enumerate(PR)]))
json.dump(d,open(B/'composition_rules.json','w'),ensure_ascii=False,indent=1); print(len(rules),len(PR),len(P))
# 공통 후보
arc=Path('docs/ike/archive/bowed_strings_before_p2f.json'); f=Path('docs/ike/common/bowed_strings.json')
if not arc.exists(): arc.write_text(f.read_text())
b=json.loads(arc.read_text())
J={1:('근거 부족',[24],'줄마다 한 음이라는 말을 이 악기에 직접 한 비백과 단체가 모자라다'),2:('근거 부족',[25],'이웃한 줄이라는 말이 모자라다. 두 음 겹음은 조건부다(DBS-I-023)'),3:('근거 부족',[29],'이 악기에서 세 음이 함께 울린다고 직접 말한 자료가 모자라다. TOR은 합주 악구에서 세 음과 네 음 화음을 피하라고 한다(DBS-I-028)'),4:('근거 부족',[32],'이 악기를 직접 말한 자료가 모자라다'),5:('근거 부족',[38],'이 악기를 직접 말한 자료가 모자라다'),6:('근거 부족',[67],'이 악기에서 개방현을 피한다는 자료가 모자라다'),
 7:('확인',[48,49,50,51,52],'다섯 주법이 모두 승인됐다'),8:('확인',[46],'활이 짧아 한 활의 시간이 더 짧다는 말이 함께 붙는다. 비올라가 보류, 첼로가 조건부라 공통은 아니다'),9:('확인',[59,60,55,71,56,57,58],'일곱 주법이 승인됐다. 비올라와 첼로가 조건부라 공통은 아니다'),10:('확인',[72],'네 음정이 승인됐다. 비올라와 첼로가 조건부라 공통은 아니다'),11:('조건부 적용',[75,76],'음정은 승인됐지만 관현악에서는 인공 하모닉스를 피한다'),12:('확인',[53],'흔한 쓰임이라는 말까지다'),13:('확인',[43],'승인됐다'),14:('확인',[78],'몇 초라는 말까지다. 숫자는 자료마다 달라 공통으로 두지 않는다. Stevens의 약음기 문장은 Hugill과 같아 따로 세지 않았다')}
MAP={'조건부 적용':{'conditional','approved'},'확인':{'approved'},'근거 부족':{'held'}}
for c in b['candidates']:
    st,ids,why=J[int(c['id'][4:])]; assert {C[x]['verdict'] for x in I(*ids)}<=MAP[st],(c['id'],[(x,C[x]['verdict']) for x in I(*ids)])
    c['status']['double_bass']=st; c['confirmed_on']['double_bass']=', '.join(I(*ids)) if st!='근거 부족' else ''; c['held_on']['double_bass']=I(*ids) if st=='근거 부족' else []
    c['why_double_bass']=why; c['common']=all(v=='확인' for v in c['status'].values())
b.update(schema='ike.family_candidates.v3',date=D,confirmed_common=[c['id'] for c in b['candidates'] if c['common']],scope_of_common='바이올린, 비올라, 첼로, 더블베이스',how_to_use='confirmed_common만 네 악기의 공통 지식이다. 배포 데이터는 여전히 악기마다 그 악기의 주장에서만 만든다. 숫자(줄 길이, 손 폭, 인원, 활 길이, 약음기 시간)는 공통으로 두지 않는다',decided_in='P2-F. 기준은 IKE_P2F_DOUBLE_BASS_PLAN.md에 조사 전에 적었다')
b['status_values'].update({'근거 부족':'더블베이스를 직접 말한 자료가 4판 기준에 모자람','악기별 예외':'일반 원칙은 맞지만 더블베이스에서 다름','공통 적용 불가':'더블베이스에서는 맞지 않음'})
b['status']='confirmed_four' if False else 'common_decided'
f.write_text(json.dumps(b,ensure_ascii=False,indent=1)); print('공통',b['confirmed_common'])
