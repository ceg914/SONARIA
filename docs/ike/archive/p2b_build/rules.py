import json,sys
base=json.load(open('docs/ike/clarinet/composition_rules.json'))
FREE='그대로 둔다. 표시만 단다'
def build(inst):
    v=inst=='viola'; pre='VLA' if v else 'VCL'; ko='비올라' if v else '첼로'
    C={c['id']:c for c in json.load(open(f'docs/ike/{inst}/research.json'))['claims']}; R=[];U=[]
    def r(topic,rule,enf,claims,act,nature,real,calc=None,note=None,free=FREE,setting='both'):
        cs=[f'{pre}-I-{i:03}' for i in claims]
        d=dict(id=f'{pre}-R-{len(R)+1:02}',topic=topic,rule=rule,enforcement=enf,layers=sorted({C[x]['layer'] for x in cs}),claims=cs,ai_action=act,nature=nature,about='instrument',modes=dict(realistic=real,free=free),setting=setting)
        if calc:d['calculator']=calc
        if note:d['note']=note
        R.append(d)
    def u(t,why,cl,ask): U.append(dict(topic=t,enforcement='none',why=why,claims=[f'{pre}-I-{i:03}' for i in cl],if_user_asks=ask))
    low='C3(48)' if v else 'C2(36)'
    r('최저음',f'표준 조율에서 {low}보다 낮은 음은 {ko}로 낼 수 없다.','hard',[2,1],'벗어난 음을 표시한다. 스스로 옥타브를 옮기지 않는다','impossible','연주할 수 없는 음이라고 알리고 고치게 한다',None,'스코르다투라를 사용자가 고르면 적용하지 않는다')
    if v:
        r('현 배정과 겹음','표준 조율의 네 줄에서 한 연주자가 함께 울리는 음은 서로 다른 줄에 하나씩 놓여야 하므로 네 음까지다. 낮은 음부터 세어 첫째 음이 C3(48), 둘째 음이 G3(55), 셋째 음이 D4(62), 넷째 음이 A4(69)보다 낮으면 함께 울릴 수 없다.','hard',[13,1],'걸리는 음을 표시하고 펼치기, 나누기(divisi), 음 바꾸기를 안으로 낸다','impossible','한 연주자가 함께 울릴 수 없다고 알리고 고치게 한다','chord_fits','통과해도 연주하기 쉽다는 뜻은 아니다. 스코르다투라를 고르면 적용하지 않는다','그대로 둔다. 표시만 단다','solo')
        r('세 음과 네 음','한 연주자가 활로 켜는 세 음은 세게 켤 때 잠깐 함께 울릴 수 있고 보통은 펼친다. 네 음은 보통 펼치며 바이올린보다 어렵다. 나누기(divisi)는 연주자가 여럿일 때의 대안으로만 낸다. 피치카토 화음에는 적용하지 않는다.','conditional',[15,16],'여리거나 길게 끄는 세 음·네 음에 펼침을 제안한다','uncommon','조건을 알리고 경고한다',setting='solo')
        r('손가락 배치','이웃한 줄에 놓았을 때 각 음이 개방현에서 떨어진 반음 수를 보여 준다. 운지는 바이올린과 거의 같지만 간격을 더 벌린다고 알린다. 닿기 쉽다거나 안 된다고 판정하지 않는다.','advisory',[18,8,17],'배치와 간격만 보인다. 바이올린의 반음 5개 기준을 쓰지 않는다','unconfirmed','표시만 한다','chord_shapes','비올라의 손 폭은 승인된 값이 없다(VLA-I-017 보류)',setting='solo')
    else:
        r('현 배정과 겹음','함께 울릴 음을 서로 다른 줄에 하나씩 놓는 배치를 찾는다. 낮은 음부터 첫째 음이 C2(36), 둘째 음이 G2(43), 셋째 음이 D3(50), 넷째 음이 A3(57)보다 낮으면 놓을 수 있는 배치가 없다고 알리고 근거가 보류 상태라고 함께 적는다.','advisory',[14,1],'펼치기, 나누기(divisi), 음 바꾸기를 안으로 낸다. 음을 고치지 않는다','unconfirmed','표시만 한다','chord_fits','줄마다 한 음이라는 말을 첼로에 직접 한 비백과 단체가 없어 강제하지 않는다(VCL-I-014 보류)',setting='solo')
        r('세 음과 네 음','한 연주자가 활로 켜는 세 음과 네 음 화음은 보통 펼쳐서 내므로 펼침 표시를 권한다. 센 세 음이 잠깐 함께 울리는지는 자료가 갈린다고 알린다. 나누기(divisi)는 연주자가 여럿일 때만 제안한다. 피치카토 화음에는 적용하지 않는다.','conditional',[16],'펼침이나 divisi를 제안한다','uncommon','조건을 알리고 경고한다',None,'센 세 음이 잠깐 함께 울리는지는 자료가 갈린다(VCL-I-017 보류)',setting='solo')
        r('손가락 배치','이웃한 줄에 놓았을 때 각 음이 개방현에서 떨어진 반음 수를 보여 준다. 음 사이가 바이올린과 비올라보다 멀다고 알린다. 닿기 쉽다거나 안 된다고 판정하지 않는다.','advisory',[9,19,21],'배치와 간격만 보인다. 바이올린의 반음 5개 기준을 쓰지 않는다','unconfirmed','표시만 한다','chord_shapes','보통 자리 3도, 엄지 포지션 4도는 TOR 한 단체의 말이다(보류)',setting='solo')
    near='반음 5개(가정)' if v else '반음 4개(TOR 한 단체의 3도)'
    r('포지션 이동과 현 이동','선율은 손 자리를 덜 옮기고 가까운 줄을 쓰는 배정을 예로 먼저 보여 준다. 셈에 쓴 한 자리의 폭은 확인되지 않은 가정이라고 함께 알린다. 운지는 하나로 정해지지 않는다.','advisory',[53,46] if v else [59,52],'배정 하나를 예로 보인다. 사용자가 적은 운지를 바꾸지 않는다','unconfirmed','표시만 한다','plan',f'한 자리의 폭은 {near}로 두었다. 비용의 숫자는 도구가 정한 것이고 자료의 값이 아니다'+('' if v else '. 엄지 포지션은 셈에 넣지 않았다'),setting='solo')
    r('높은 음',('A6(93)' if v else 'A5(81)')+'보다 높은 음은 이 데이터에서 승인되지 않았다고 알린다. 한계라고 말하지 않는다.'+('' if v else ' 높은 음역에서는 엄지 포지션을 쓴다고 알린다.'),'advisory',[3] if v else [3,20],'막지 않고 알린다','unconfirmed','표시만 한다',None,('C7(96)' if v else 'C6(84)')+'까지 싣는 그림이 있다')
    if v: r('음자리표','비올라 파트는 나는 음 그대로 알토 음자리표로 적고 높은 음이 이어지면 높은음자리표로 바꾼다.','advisory',[5,6],'음을 옮기지 않는다','notation','나는 음 그대로 적는다',free='나는 음 그대로 적는다')
    else: r('음자리표','첼로 파트는 나는 음 그대로 낮은음자리표로 적고 높아지면 테너 음자리표나 높은음자리표로 바꾼다.','advisory',[5,6],'음을 옮기지 않는다','notation','나는 음 그대로 적는다',None,'옛 악보의 높은음자리표는 한 옥타브 높게 적은 것이 있다',free='나는 음 그대로 적는다')
    if v: r('하모닉스','자연 하모닉스는 여섯째 배음까지를 먼저 쓴다. 인공 하모닉스는 짚은 음의 완전4도 위를 건드려 24반음 위의 음을 낸다. 완전5도 위를 건드리면 19반음 위의 음이 난다.','conditional',[28,29,30,31],'나는 음을 적으면 줄, 짚는 음, 건드리는 음을 보인다. 완전4도를 먼저 보인다','uncommon','조건에 맞지 않으면 경고한다','natural_harmonics, artificial_harmonics',setting='both')
    else: r('하모닉스','자연 하모닉스는 여섯째 배음까지를 먼저 쓴다. 인공 하모닉스는 엄지 포지션으로 짚은 음의 완전4도 위를 건드려 24반음 위의 음을 낸다. 완전5도를 건드리는 방법은 제안하지 않는다.','conditional',[34,35,36],'나는 음을 적으면 줄, 짚는 음, 건드리는 음을 보이고 엄지로 옮길 시간을 두라고 알린다','uncommon','조건에 맞지 않으면 경고한다','natural_harmonics, artificial_harmonics','완전5도는 자료가 갈린다(VCL-I-037 보류)')
    k=(lambda a,b: a if v else b)
    r('활 길이','긴 이음줄은 빠르기와 셈여림에 따라 한 활에 켜지 못할 수 있다. 세고 느릴수록 활을 나누는 안을 낸다.'+k('',' 첼로 활은 바이올린과 비올라의 활보다 짧다.'),'advisory',k([45],[51,11]),'몇 초까지 된다고 말하지 않는다','unconfirmed' if v else 'uncommon','표시만 한다',None,'TOR의 시간표는 바이올린과 비올라의 값이고 한 단체뿐이다')
    r('활 방향','강박은 내림활, 여린박은 올림활로 시작하는 안을 낸다.','advisory',k([44],[50]),'사용자가 적은 활 표시를 바꾸지 않는다','musical','제안만 한다')
    r('약음기','약음기를 달 때와 뗄 때 몇 초를 비우기를 권한다. Hugill은 5초쯤을 권한다.','advisory',k([43],[49]),'비는 시간이 짧으면 알린다','uncommon','표시만 한다')
    r('합주의 화음','합주 파트의 화음은 나누어(divisi) 연주하는 것으로 본다. 한 연주자의 줄 배정과 손 폭을 합주 전체에 적용하지 않는다.','advisory',k([57],[63]),'나눌 성부 수를 묻는다. 겹음으로 켜라고 적힌 곳만 독주 규칙으로 본다','musical','제안만 한다',setting='section')
    u('떨어진 줄의 겹음','이웃한 줄이어야 한다는 말의 근거가 모자란다',k([14],[15]),'어려울 것이라고 출처를 붙여 알리고 막지 않는다')
    u('개방현을 피하는 습관','이 악기를 직접 말한 다른 단체의 자료가 없다',k([47],[53]),'바이올린과 관현악 일반의 말이라고 알린다')
    u('개방현 비브라토','근거가 모자란다',k([48],[54]),'막지 않는다')
    u('한 활의 초','숫자를 말한 단체가 하나뿐이다',k([58],[64]),k('TOR의 값이라고 출처를 붙여 알릴 수 있다','첼로의 숫자는 모른다고 답한다'))
    u('피치카토의 빠르기','숫자를 말한 단체가 하나뿐이다',k([39],[45]),'Hugill의 값이라고 출처를 붙여 알릴 수 있다')
    u('관현악에서 권하는 윗끝','비백과 자료가 없다',[4],'모른다고 답한다')
    if not v: u('네 음의 동시 발음','한 단체만 말한다',[18],'펼침을 권한다'); u('완전5도 인공 하모닉스','자료가 갈린다',[37],'TOR은 불가능하다고 적었다고 알린다')
    f=f'docs/ike/{inst}/composition_rules.json'
    d=dict(schema='ike.composition_rules.v2',instrument=inst,profile_id=json.load(open(f'docs/ike/{inst}/research.json'))['profile_id'],patch=None,date='2026-12-24',status='제품에 통합하지 않은 설계 자료',levels=base['levels'],nature=base['nature'],about=base['about'],modes=base['modes'],settings=dict(solo='한 연주자. 줄 배정과 손의 제약을 본다',section='여러 연주자. 화음은 나누는 것으로 본다',both='둘 다'),defaults=dict(application_first=f'배포 데이터({inst}_approved.json)의 application이 이 규칙보다 먼저다',pitch='규칙의 음은 모두 나는 음(MIDI 번호)이다'),rules=R,unconfirmed=U,rev=2)
    json.dump(d,open(f,'w'),ensure_ascii=False,indent=1)
for i in('viola','cello'): build(i)
