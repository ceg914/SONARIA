import json
D={i:{c['id']:c for c in json.load(open(f'docs/ike/{i}/research.json'))['claims']} for i in('piano','grand_piano','upright_piano')}
A,C,E,H='확인','조건부 적용','예외','보류'
T=[('PIA-01','건반은 88개이고 A0부터 C8까지다',A,A,['PNO-I-001','PNO-I-002','PNO-I-003'],'85건·97건·108건 악기가 있다(백과, Yamaha). 표준 88건의 말로 좁혔다. 종류를 가리지 않는 예외다'),
('PIA-02','적은 음과 나는 음이 같고, 두 단의 큰보표에 적는다',H,H,['PNO-I-004','PNO-I-005'],'직접 말한 비백과 자료가 모자란다'),
('PIA-03','건반이 해머를 던져 줄을 치고, 해머는 줄에 닿기 전에 건반에서 풀려난다',A,C,['PNO-I-008'],'KTH가 잰 것은 그랜드 액션이다. 업라이트를 직접 말한 곳은 백과뿐이다'),
('PIA-04','세게 치면 소리가 커질 뿐 아니라 밝아진다',A,A,['PNO-I-009'],'업라이트에서 다르다는 말을 찾지 못했다'),
('PIA-05','건반을 떼면 댐퍼가 줄을 눌러 소리를 멈춘다',C,C,['PNO-I-010'],'맨 위쪽 음에는 댐퍼가 없을 수 있다'),
('PIA-06','가장 높은 음들에는 댐퍼가 없다',H,H,['PNO-I-011'],'음 이름을 말한 자료는 그랜드의 예다'),
('PIA-07','음 하나에 줄이 하나에서 셋까지 있고 낮은 줄은 구리선을 감는다',A,A,['PNO-I-012','PNO-I-013'],'Blüthner의 넷째 줄은 공명용으로 더한 줄이고 한 제조사의 것이다. 음역 숫자는 콘서트 그랜드의 값이라 공통으로 쓰지 않는다'),
('PIA-08','소리는 친 뒤 계속 줄어들고, 처음은 빠르게 나중은 느리게 준다',C,C,['PNO-I-014'],'보통의 경우다. 높은 음이 빨리 사라진다는 말은 보류(PNO-I-015)'),
('PIA-09','오른쪽 페달은 댐퍼를 모두 들어 음을 이어지게 한다',A,C,['PNO-I-016','PNO-I-018'],'댐퍼를 모두 드는 것은 두 악기가 같다. Piano Buyer의 Schimmel 리뷰는 섬세한 반 페달이 업라이트에서는 드물다고 적었다'),
('PIA-10','댐퍼를 들면 치지 않은 줄도 함께 울린다',A,A,['PNO-I-017'],'업라이트에서 다르다는 말을 찾지 못했다'),
('PIA-11','왼쪽 페달은 소리를 여리게 한다. 방식은 악기마다 다르다',C,A,['PNO-I-021'],'그랜드에서는 음색 변화가 주된 효과이고 센 소리는 거의 그대로라는 자료가 있다'),
('PIA-12','한 손은 다섯 음까지가 보통이고, 닿는 폭은 손 크기에 달렸다',C,C,['PNO-I-022'],'폭이 사람마다 다르다는 것만 승인. 음 수(PNO-I-006), 9도(PNO-I-023), 손가락 사이(PNO-I-024)는 보류'),
('PIA-13','닿지 않는 화음은 펼치거나 페달로 잇는다',C,C,['PNO-I-020'],'페달로 잇는 것만 승인. 펼치기(PNO-I-031)는 보류'),
('PIA-14','화음이 바뀌면 페달을 갈아 밟는다',H,H,['PNO-I-019'],'방법을 말한 비백과 단체가 하나다'),
('PIA-15','같은 건반을 다시 치려면 건반이 어느 만큼 돌아와야 한다',E,H,['GPN-I-004'],'그랜드는 끝까지 놓지 않아도 된다. 업라이트의 깊이(UPN-I-006)와 공통 문장(PNO-I-033)은 보류'),
('PIA-16','낮은 음역의 촘촘한 화음은 탁하게 들린다',A,A,['PNO-I-032'],'경향이다. 자료의 말은 탁하다가 아니라 어둡고 무겁다이다')]
o=dict(schema='ike.family_candidates.v2',family='piano',date='2026-12-24',status='held_by_correction_ratio',
 how_to_use='공통 주장의 비교 검토 수정 비율이 38.1%로 상한 30%를 넘었다. 그래서 두 악기에서 모두 확인된 후보도 confirmed_common이 아니라 waiting_for_decision에 둔다. 사용자가 정하기 전에는 배포하거나 다른 악기의 근거로 쓰지 않는다',candidates=[])
al={**D['piano'],**D['grand_piano'],**D['upright_piano']}
for id,st,g,u,ids,ex in T:
    assert all((al[i]['verdict']=='held')==(H in(g,u) and g==u) for i in ids),id
    o['candidates'].append(dict(id=id,statement=st,claims=ids,status=dict(grand_piano=g,upright_piano=u),exception_search=ex,both_confirmed=g==u==A,common=False))
o['confirmed_common']=[]; o['waiting_for_decision']=[x['id'] for x in o['candidates'] if x['both_confirmed']]
json.dump(o,open('docs/ike/common/piano.json','w'),ensure_ascii=False,indent=1); print(o['waiting_for_decision'])
