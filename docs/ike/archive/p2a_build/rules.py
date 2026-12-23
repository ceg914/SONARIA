import json
R=[]
L={**{f'VLN-I-{i:03}':'physical' for i in range(1,16)},**{f'VLN-I-{i:03}':'performance' for i in range(16,64)}}
FREE='그대로 둔다. 표시만 단다'
def r(topic,rule,enf,claims,act,nature,real,calc=None,note=None,free=FREE):
    cs=[f'VLN-I-{i:03}' for i in claims]
    d=dict(id=f'VLN-R-{len(R)+1:02}',topic=topic,rule=rule,enforcement=enf,layers=sorted({L[x] for x in cs}),claims=cs,ai_action=act,nature=nature,about='instrument',modes=dict(realistic=real,free=free))
    if calc:d['calculator']=calc
    if note:d['note']=note
    R.append(d)
r('최저음','표준 조율에서 G3(55)보다 낮은 음은 바이올린으로 낼 수 없다.','hard',[5,4],'벗어난 음을 표시한다. 스스로 옥타브를 옮기지 않는다','impossible','연주할 수 없는 음이라고 알리고 고치게 한다',None,'줄을 낮춰 매는 스코르다투라를 사용자가 고르면 적용하지 않는다')
r('현 배정과 겹음','표준 조율의 네 줄에서 한 연주자가 함께 울리는 음은 서로 다른 줄에 하나씩 놓여야 하므로 네 음까지다. 낮은 음부터 세어 첫째 음이 G3(55), 둘째 음이 D4(62), 셋째 음이 A4(69), 넷째 음이 E5(76)보다 낮으면 함께 울릴 수 없다. 스코르다투라를 고르면 적용하지 않는다.','hard',[12,4],'걸리는 음을 표시하고 펼치기, 여러 연주자가 나누기(divisi), 음 바꾸기를 안으로 낸다','impossible','한 연주자가 함께 울릴 수 없다고 알리고 고치게 한다','chord_fits','통과했다고 해서 연주하기 쉽다는 뜻이 아니다. 여러 명이 나누어 맡는 파트에는 한 명이 맡는 음에만 적용한다')
r('세 음과 네 음','활로 켜는 세 음은 세게 켤 때 잠깐 함께 울릴 수 있고 보통은 펼친다. 활로 켜는 네 음은 보통 펼치거나 여러 연주자가 나눈다. 피치카토 화음에는 적용하지 않는다.','conditional',[32,33],'여린 세 음이나 길게 끄는 세 음·네 음 화음에 펼침을 제안한다','uncommon','조건을 알리고 경고한다',None,'네 음을 정확히 동시에 낼 수 있는지는 자료가 갈린다(VLN-I-034 보류)')
r('손가락 배치','이웃한 줄에 놓았을 때 각 음이 그 줄 개방현에서 떨어진 반음 수를 견주어 차이가 5 안이면 닿기 쉬운 겹음으로 보여 준다. 넓으면 어려울 수 있다고 알린다. 두 줄을 모두 짚는 완전5도는 음정을 맞추기 어려울 수 있다고 함께 알린다. 개방현은 손 폭에 넣지 않는다.','advisory',[14,16,17],'닿기 쉬운 배치를 먼저 보여 준다. 넓은 겹음을 불가능하다고 말하지 않는다','unconfirmed','표시만 한다','chord_shapes, comfortable','반음 5개는 제1포지션의 한 줄에서 잰 폭이다(VLN-I-014). 겹음의 넓이를 말하는 자료는 모자라 제안에만 쓴다')
r('포지션 이동과 현 이동','선율은 손 자리를 덜 옮기고 가까운 줄을 쓰는 배정을 예로 먼저 보여 준다. 이 기준은 한 단체(TOR)의 말과 도구의 셈이며 운지는 하나로 정해지지 않는다.','advisory',[20,38],'배정 하나를 예로 보인다. 사용자가 적은 운지를 바꾸지 않는다','unconfirmed','표시만 한다','plan','비용의 숫자는 도구가 정한 것이고 자료의 값이 아니다. 음의 빠르기는 보지 않는다')
r('높은 음','제7포지션보다 높은 자리가 필요하면 음정이 어렵고 위험할 수 있다고 알린다. E7(100)보다 높은 음은 이 데이터에서 확인하지 못했다고 알린다.','conditional',[21,6,7],'막지 않고 알린다','uncommon','경고한다',None,'E7은 한계가 아니다. Philharmonia의 음역 그림은 G7(103)까지 싣는다')
r('개방현','개방현은 짚은 음과 음색이 다르다. 드러나는 선율에서는 같은 음을 아래 줄에서 짚는 안을 함께 보인다.','advisory',[26,24],'개방현을 쓸 수 있는 자리와 피할 수 있는 자리를 표시한다','musical','제안만 한다',None,'G3은 가장 낮은 줄의 개방현이라 짚는 안이 없다.')
r('활 길이','긴 이음줄은 빠르기와 셈여림에 따라 한 활에 켜지 못할 수 있다. 세고 느릴수록 활을 나누는 안을 낸다.','advisory',[36],'몇 초까지 된다고 말하지 않는다','uncommon','표시만 한다',None,'TOR의 시간표는 한 단체뿐이라 숫자를 규칙에 넣지 않는다(VLN-I-037 보류)')
r('하모닉스','자연 하모닉스는 개방현 위 12·19·24·28반음의 음을 먼저 쓴다. 31반음(여섯째 배음)은 막지 않고 덜 안전하다고 알린다. 인공 하모닉스는 짚은 음의 완전4도 위를 건드려 24반음, 완전5도 위를 건드려 19반음 위의 음을 내며 완전5도 쪽은 더 위험하다고 알린다. 짚는 음은 그 줄의 개방현보다 높아야 한다.','conditional',[52,53,54,55],'나는 음을 적으면 줄, 짚는 음, 건드리는 음을 보인다. 완전4도를 먼저 보인다','uncommon','조건에 맞지 않으면 경고한다','natural_harmonics, artificial_harmonics','반음 28은 평균율에서 약 14센트 높게 적은 값이다. 장3도 건드리기는 드물다고 함께 알린다. 31반음은 UNSW의 배음표에서 왔다')
r('활 방향','강박은 내림활, 여린박은 올림활로 시작하는 안을 낸다.','advisory',[44],'사용자가 적은 활 표시를 바꾸지 않는다','musical','제안만 한다')
r('약음기','약음기를 달 때와 뗄 때 각각 5초쯤 비우기를 권한다. TOR은 달 때 적어도 4초, 뗄 때 2초를 든다.','advisory',[60],'비는 시간이 짧으면 알린다','uncommon','표시만 한다')
r('악보의 음','바이올린 파트는 나는 음 그대로 적고 높은음자리표를 쓴다.','advisory',[9,10],'음을 옮기지 않는다','notation','나는 음 그대로 적는다',None,'하모닉스를 짚는 자리로 적을 때는 예외다',free='나는 음 그대로 적는다')
U=[]
def u(t,why,cl,ask): U.append(dict(topic=t,enforcement='none',why=why,claims=[f'VLN-I-{i:03}' for i in cl],if_user_asks=ask))
u('떨어진 줄의 겹음','이웃한 줄이어야 한다는 말을 바이올린에 대고 한 단체가 Stevens뿐이다',[13],'어려울 것이라고 출처를 붙여 알리고 막지 않는다')
u('네 음의 동시 발음','자료가 갈린다',[34],'펼침을 권하고 막지 않는다')
u('개방현 비브라토','자료가 갈린다',[27],'보통 하지 않는다고 알리고 막지 않는다')
u('한 활의 초, 연주법별 빠르기','숫자를 말한 단체가 하나뿐이다',[37,43,48],'TOR의 값이라고 출처를 붙여 알릴 수 있다')
u('활과 피치카토를 바꾸는 시간','자료가 갈린다',[49],'숫자로 막지 않는다')
u('보통 쓰는 가장 높은 음','비백과 자료가 없다',[8],'모른다고 답한다')
u('10도 겹음과 손 크기','백과류뿐이다',[16],'손을 늘려 잡는다고 알리고 막지 않는다')
base=json.load(open('docs/ike/clarinet/composition_rules.json'))
json.dump(dict(schema='ike.composition_rules.v2',instrument='violin',profile_id='profile.violin.modern_acoustic',patch=None,date='2026-12-23',status='제품에 통합하지 않은 설계 자료',levels=base['levels'],nature=base['nature'],about=base['about'],modes=base['modes'],defaults=dict(application_first='배포 데이터(violin_approved.json)의 application이 이 규칙보다 먼저다',pitch='규칙의 음은 모두 나는 음(MIDI 번호)이다'),rules=R,unconfirmed=U,rev=2),open('docs/ike/violin/composition_rules.json','w'),ensure_ascii=False,indent=1)
P=[]
def p(t,rule,cl,act,note):
    P.append(dict(id=f'VLK-R-{len(P)+1:02}',topic=t,rule=rule,enforcement='advisory',layers=sorted({'patch' if c[4]=='P' else 'engine' for c in cl}),claims=cl,ai_action=act,nature='sound',about='patch',modes=dict(realistic='표시만 한다. 실제 악기의 한계라고 말하지 않는다',free='막지 않는다. 표시만 한다'),note=note))
p('소리 나는 건반','SViolin-KS.sfz의 연주 건반은 55~96번이고 36~39번은 지속음·트레몰로·스피카토·피치카토를 고른다.',['VLK-P-001','VLK-P-002','VLK-P-003'],'97번부터는 이 음원에서 소리가 나지 않는다고 알린다. 옥타브를 옮기지 않는다','실제 악기는 E7(100)까지 낸다는 근거가 있다(VLN-I-006)')
p('피치카토의 빠지는 음','피치카토 95번과 96번은 칠 때마다 무작위로 소리가 나지 않을 수 있다. 77번도 velocity 62 이하에서 그렇다.',['VLK-E-001','VLK-P-005'],'이 자리에 피치카토가 있으면 소리가 빠질 수 있다고 알린다','40번씩 쳐서 95번 24번, 96번 20번, 77번(velocity 62 이하) 21번이 빠졌다(variant_gap_ks.json). 명세 4판의 PE-08은 이 결함을 찾지 못했다')
p('긴 음','루프가 없어 계속 눌러도 녹음이 끝나면 소리도 끝난다. velocity 100으로 잰 57·76·93번에서 지속음은 11.6~16.2초, 트레몰로는 5.5~7.2초에 끝난다. 따로 잰 14개 건반은 지속음 9.7~15.3초, 트레몰로 4.5~9.8초에 40 dB 작아진다.',['VLK-P-007','VLK-E-007'],'트레몰로가 4.5초보다 길거나 지속음이 9.7초보다 길면 끝까지 이어지지 않을 수 있다고 알린다','한 활의 길이가 아니다')
p('트레몰로의 음높이','velocity 100에서 트레몰로 59~65번은 29.9~32.9센트, 77번은 22.1센트 낮다. 지속음은 42개 건반 가운데 83번만 20.1센트 낮아 경고다.',['VLK-E-002'],'트레몰로를 다른 악기와 겹치면 음이 낮게 들릴 수 있다고 알린다. 음높이를 스스로 고치지 않는다','귀로 확인하지 않았다')
p('이웃 건반의 크기','velocity 100에서 이웃한 건반의 크기 차가 큰 자리가 있다. 가장 큰 곳은 지속음 58-59번 8.06 dB, 트레몰로 89-90번 6.24 dB, 스피카토 58-59번 12.51 dB, 피치카토 75-76번 15.14 dB다.',['VLK-E-009'],'선율이 이 자리를 지나면 크기가 갑자기 달라질 수 있다고 알린다','실제 바이올린의 음역별 크기가 아니다')
p('반복음','지속음과 트레몰로는 같은 음을 되풀이하면 같은 녹음이 나온다. 스피카토는 녹음을 번갈아, 피치카토는 무작위로 골라 쓴다. 잰 57·76·93번에서는 각각 두 가지였다. 피치카토는 같은 녹음이 이어질 수 있다.',['VLK-P-005','VLK-E-008'],'지속음을 빠르게 되풀이하면 기계처럼 들릴 수 있다고 알린다','귀로 확인하지 않았다')
d=json.load(open('docs/ike/violin/composition_rules.json')); d['patch_rules']=dict(patch='vsco2ce.violin_ks',measured_in='docs/ike/violin/patch_results_ks.json',rules=P); json.dump(d,open('docs/ike/violin/composition_rules.json','w'),ensure_ascii=False,indent=1)
