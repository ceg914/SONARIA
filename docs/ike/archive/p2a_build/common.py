import json
def k(i,s,v,look,fam,note=None): 
    d=dict(id=f'BOW-{i:02}',statement=s,confirmed_on={'violin':v},family_wording=fam,check_on_new_instrument=look,status={'viola':'unverified','cello':'unverified','double_bass':'unverified'})
    if note:d['note']=note
    return d
Y='자료가 활현악기 전체를 두고 말함'; N='바이올린만 말하는 자료'; M='둘 다 있음'
c=[k(1,'한 연주자가 함께 울리는 음은 서로 다른 줄에 하나씩 놓여야 한다. 그래서 낮은 음부터 k번째 음은 k번째 줄의 개방현보다 낮을 수 없다.','VLN-I-012','줄의 수와 개방현 음을 그 악기의 승인 값으로 바꾼다. 계산 방법은 그대로 쓸 수 있는지 시험한다',N),
k(2,'이웃한 두 줄을 함께 그어 두 음을 이어 낼 수 있다.','VLN-I-011','첼로의 엄지 포지션, 베이스의 겹음 범위',M,'이웃해야 한다는 말은 바이올린에서도 보류(VLN-I-013)'),
k(3,'세 음 화음은 세게 켤 때 잠깐 함께 울리고 보통은 펼친다.','VLN-I-032','더블베이스는 이 방법으로 세 음을 내지 못한다고 TOR이 적었다. 첼로와 비올라는 따로 확인',M),
k(4,'손이 위로 갈수록 음 사이 간격이 좁아진다.','VLN-I-015','첼로와 베이스는 간격이 더 넓고 운지 체계가 다르다. 반음 폭의 숫자는 옮기지 않는다',M),
k(5,'같은 음을 낮은 줄의 높은 자리에서 켜면 더 어둡다.','VLN-I-024','줄별 음색 이름은 악기마다 따로',M),
k(6,'개방현은 짚은 음과 음색이 다르고, 드러나는 선율에서는 피하는 편이다.','VLN-I-026','개방현의 음 이름만 바꿔 확인',M),
k(7,'레가토, 데타셰, 마르텔레, 스타카토, 스피카토는 활의 움직임으로 구별한다.','VLN-I-035, VLN-I-039, VLN-I-040, VLN-I-041, VLN-I-042','베이스와 첼로에서 활이 튀는 빠르기와 무게가 다른지',M),
k(8,'긴 이음줄이 한 활에 들어가는지는 빠르기와 셈여림에 달렸다.','VLN-I-036','TOR의 한 활 시간표는 바이올린과 비올라의 값이다. 첼로와 베이스는 활이 짧아 더 짧게 간다고 하고 숫자는 적지 않았다. 바이올린에서도 숫자는 보류',Y),
k(9,'피치카토, 스냅 피치카토, 활 트레몰로, 손가락 트레몰로, 술 폰티첼로, 술 타스토, 콜 레뇨를 쓸 수 있다.','VLN-I-045, VLN-I-047, VLN-I-050, VLN-I-051, VLN-I-058, VLN-I-059','손가락 트레몰로의 넓이는 손 폭에 달려 악기마다 다르다',M),
k(10,'자연 하모닉스는 개방현을 2·3·4·5로 나눈 자리에서 12·19·24·28반음 위의 음을 낸다.','VLN-I-052','물리 비율은 같다. 쓸 만한 배음의 수는 악기마다 확인',M),
k(11,'인공 하모닉스는 완전4도 위를 건드려 두 옥타브 위의 음을 낸다.','VLN-I-054','완전5도 건드리기는 첼로에서 불가능하다고 TOR이 적었다. 첼로는 엄지를 쓰는지 확인',M),
k(12,'내림활은 강박에, 올림활은 여린박에 흔히 쓴다.','VLN-I-044','첼로와 베이스는 활이 움직이는 방향의 이름이 몸 기준으로 다르다(TOR)',M),
k(13,'한 파트에 두 음을 적고 divisi라고 하면 연주자들이 나누어 맡는다.','VLN-I-062','인원수는 악기마다 다르다',Y),
k(14,'약음기를 달고 떼는 데 몇 초가 든다.','VLN-I-060','첼로와 베이스의 약음기 크기와 시간',M)]
d=dict(schema='ike.family_candidates.v2',family='bowed_strings',date='2026-12-23',status='candidate',how_to_use='비올라, 첼로, 더블베이스를 조사할 때 확인할 것의 목록이다. 바이올린에서만 승인했으므로 다른 악기에서는 승인된 사실이 아니다. 악기마다 status와 예외를 따로 적고, 배포 데이터는 그 악기의 주장에서만 만든다. AI와 제품이 직접 읽지 않는다',candidates=c,
violin_only=[dict(what='개방현 G3·D4·A4·E5와 최저음 G3',claims=['VLN-I-004','VLN-I-005']),dict(what='E7까지 낸다는 확인과 정해진 최고음이 없다는 말',claims=['VLN-I-006','VLN-I-007']),dict(what='이조하지 않고 높은음자리표를 쓴다',claims=['VLN-I-009','VLN-I-010']),dict(what='G현의 음색, 제7포지션 위의 주의',claims=['VLN-I-021','VLN-I-022']),dict(what='완전5도 건드리기 인공 하모닉스, 네 음 화음',claims=['VLN-I-054','VLN-I-033']),dict(what='제1·제2 바이올린 편성, 가장 민첩하다는 평가',claims=['VLN-I-061','VLN-I-063'])],
patch_only=dict(patch='vsco2ce.violin_ks',data='docs/ike/violin/patch_claims_ks.json',what=['피치카토 95·96번과 여린 77번이 무작위로 빠짐','트레몰로 59~65번이 30~33센트 낮음','이웃 건반의 크기 차','루프 없음','지속음에 비브라토가 이미 녹음돼 있어 끌 수 없음'],rule='다른 바이올린 음원이나 다른 활현악기로 옮기지 않는다'),
held_on_violin=['VLN-I-013','VLN-I-020','VLN-I-016','VLN-I-017','VLN-I-027','VLN-I-034','VLN-I-037','VLN-I-038'])
json.dump(d,open('docs/ike/common/bowed_strings.json','w'),ensure_ascii=False,indent=1)
m=json.load(open('docs/ike/common/knowledge_map.json'))
import hashlib,os
if not any(x['profile_id']=='profile.violin.modern_acoustic' for x in m['knowledge']):
    m['knowledge'].append(dict(profile_id='profile.violin.modern_acoustic',data='docs/ike/violin/violin_approved.json',status='partial_accepted'))
    f=os.path.expanduser('~/step0-samples/vsco2ce/SViolin-KS.sfz')
    m['patches'].append(dict(patch_id='vsco2ce.violin_ks',file='/root/step0-samples/vsco2ce/SViolin-KS.sfz',sha256=hashlib.sha256(open(f,'rb').read()).hexdigest(),library='VSCO 2 CE',license='CC0-1.0',knowledge='profile.violin.modern_acoustic',kinship='same_instrument',recorded_instrument='바이올린(독주)',measurement='docs/ike/violin/patch_results_ks.json',claims='docs/ike/violin/patch_claims_ks.json',note='정식 판정은 명세 4판. 청취 전'))
json.dump(m,open('docs/ike/common/knowledge_map.json','w'),ensure_ascii=False,indent=1)
