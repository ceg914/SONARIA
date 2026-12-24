import json,shutil
from pathlib import Path
C={c['id']:c for c in json.load(open('docs/ike/timpani/research.json'))['claims']}
base=json.load(open('docs/ike/grand_piano/composition_rules.json')); M='build/ike_timpani/meas/'; O='docs/ike/timpani/patch/'
FREE='그대로 둔다. 표시만 단다'
def R(i,topic,rule,enf,cl,act,nat,setting,note,real='표시만 한다'):
    cl=[f'TMP-I-{n:03}' for n in cl]; return dict(id=f'TMP-R-{i:02}',topic=topic,rule=rule,enforcement=enf,layers=sorted({C[x]['layer'] for x in cl}),claims=cl,ai_action=act,nature=nat,about='instrument',modes=dict(realistic=real,free=FREE),setting=setting,note=note)
W='조건을 알리고 경고한다'
rules=[
 R(1,'북에 음 나누기','곡에 필요한 음을 세트의 북에 나눌 수 있는지 살핀다. 북마다의 음역은 사용자가 쓰는 악기의 값을 받는다. 값이 없으면 판정하지 않는다.','advisory',[1,25],'북의 수와 음역을 묻고 배정표를 만든다. 스스로 음역을 정하지 않는다','musical','set','크기별 음역(TMP-I-002)과 세트의 음역(TMP-I-004)은 보류다'),
 R(2,'함께 치는 음','함께 울리는 두 음은 두 대에 나누어 칠 수 있다. 막지 않는다. 셋 이상이면 말렛을 더 쥐거나 연주자를 늘려야 할 수 있다고 알린다.','advisory',[6],'셋 이상을 새로 넣기 전에 묻는다. 최대 음 수를 말하지 않는다','uncommon','set','한 사람이 낼 수 있는 최대 음 수(TMP-I-008)는 보류다'),
 R(3,'연주 중 다시 조율하기','한 대로 다른 음을 내려면 페달로 다시 조율해야 한다. 다시 조율하는 자리와 횟수를 보이고, 쉴 틈이 있는지는 사용자가 정하게 한다.','conditional',[15,17],'다시 조율하는 자리를 표시하고 다른 북에 맡기는 안을 낸다. 몇 초라는 숫자로 막지 않는다','uncommon','single','시간(TMP-I-018)은 자료가 갈려 보류다',W),
 R(4,'글리산도의 방향','글리산도는 올라가게 쓰거나 롤과 함께 쓰는 것을 먼저 제안한다.','advisory',[20,22],'롤 없이 내려가는 글리산도에는 소리가 빨리 사라질 수 있다고 덧붙인다','musical','single','폭의 권고(TMP-I-021)는 보류다. 사용자가 북의 음역을 주면 한 북에 드는지 계산해 보인다'),
 R(5,'긴 음','소리를 이어야 하는 긴 음에는 롤을 제안한다. 한 번 치고 울리게 두는 것과 뜻이 다르다고 알린다.','advisory',[33,39],'롤인지 한 번 치는 것인지 묻는다','musical','single','롤의 빠르기(TMP-I-034)는 보류라 횟수를 정하지 않는다'),
 R(6,'두 대를 오가는 트레몰로','두 음을 빠르게 오가는 소리는 두 대에 나누어 쓸 수 있다.','advisory',[35],'두 음을 서로 다른 북에 배정해 보인다','musical','set','온음 트릴은 두 대를 한 음 차이로 맞춰야 해 제한된다는 말이 한 단체에 있다'),
 R(7,'말렛','원하는 소리를 말로 적거나 말렛의 종류를 적는다. 또렷한 타격음을 원하면 단단한 말렛을 제안한다.','advisory',[28,29],'말렛을 스스로 바꾸지 않는다. 제안만 한다','musical','single','굳기의 말은 타악기 전체의 자료에서 왔다'),
 R(8,'치는 자리','따로 적지 않으면 보통의 자리(가장자리 쪽)를 친다고 본다. 가운데를 치는 것은 특별한 음색으로 적는다.','advisory',[30,31],'가운데를 치게 하면 낮고 긴 울림이 없다고 알린다','musical','single',''),
 R(9,'울림 멈추기','음의 길이를 멈출 자리까지 정확히 적는다. 화음이 바뀌는 자리에 앞 음의 울림이 남을 수 있다고 알린다.','advisory',[37,39],'쉼표마다 손으로 멈출지 울리게 둘지 묻는다','musical','single','울림이 몇 초인지는 모른다'),
 R(10,'덮어서 치기','울림을 줄인 소리가 필요하면 막에 천이나 뮤트를 얹는 안을 낼 수 있다.','advisory',[38],'악보에 말로 적는다','musical','single',''),
 R(11,'북의 수','북의 수를 적지 않았으면 몇 대인지 묻는다. 보통은 두 대에서 다섯 대다.','advisory',[23],'묻지 못하면 네 대를 임시로 놓고 임시라고 적는다','musical','set','넷이 보통이라는 자료가 있다. 한계가 아니다'),
 R(12,'음자리표','악보로 낼 때는 보통 낮은음자리표를 쓴다.','advisory',[47],'다른 음자리표를 쓰면 그대로 둔다','notation','single','이조 여부(TMP-I-046)는 보류다'),
 R(13,'몸통 치기','몸통을 치는 지시는 악기가 상할 수 있다고 경고한다.','advisory',[32],'다른 효과를 제안한다','uncommon','single',''),
 R(14,'연주자 배정','직업 관현악단을 위한 곡이면 팀파니 연주자에게 다른 타악기를 함께 맡기지 않는 것이 보통이라고 알린다.','advisory',[51],'다른 타악기는 타악기 연주자에게 나눈다','musical','set','학교 악단이나 녹음에서는 다를 수 있다')]
U=lambda t,w,c,a:dict(topic=t,enforcement='none',why=w,claims=[f'TMP-I-{n:03}' for n in c],if_user_asks=a)
un=[U('조율을 바꾸는 시간','한 단체는 적어도 5초, 다른 단체는 거의 즉시라고 한다',[18],'두 말을 출처와 함께 보인다'),U('크기별 음역과 세트의 음역','자료가 모자라거나 높은 끝이 갈린다',[2,4,5],'값을 출처와 함께 보이고 쓰는 악기의 사양을 묻는다'),U('한 대에서 동시에 나는 음','직접 말한 자료가 없다',[7],'확인되지 않았다고 답한다'),U('한 사람이 칠 수 있는 최대 음 수','말렛 넷을 말한 단체가 하나다',[8],'출처를 붙여 알린다'),U('롤의 빠르기와 손의 차례','백과뿐이다',[34],'출처를 붙여 알린다'),U('타격의 최고 속도, 팔을 엇갈리는 연주, 악센트','말한 자료를 찾지 못했다',[],'확인되지 않았다고 답한다. 막지 않는다'),U('셈여림의 폭과 여린 소리의 난이도','한 단체뿐이다',[42,43],'출처를 붙여 알린다'),U('치지 않은 북의 울림','백과뿐이다',[41],'출처를 붙여 알린다'),U('게임 음악에서의 쓰임','말한 자료를 찾지 못했다',[],'확인되지 않았다고 답한다')]
def P(i,topic,rule,act,note,cl): return dict(id=f'TPE-R-{i:02}',topic=topic,rule=rule,enforcement='advisory',layers=['engine','patch'],claims=cl,ai_action=act,nature='sound',about='patch',modes=dict(realistic='표시만 한다. 실제 악기의 한계라고 말하지 않는다',free='막지 않는다. 표시만 한다'),setting='solo',note=note)
pr=[P(1,'단타와 롤','VSCO의 단타와 롤은 서로 다른 SFZ 파일이다. 키스위치로 바꿀 수 없다.','롤이 필요하면 롤 파일을 다른 트랙에 불러오는 안을 낸다','단타를 빠르게 되풀이해도 모든 음이 나지만 롤 녹음과 같은 소리라는 뜻은 아니다',['TMP-P-002','TMP-E-006']),
 P(2,'건반을 뗄 때','VSCO 단타는 건반을 떼도 바로 멎지 않는다. 롤은 거의 바로 멎는다.','단타를 끊어야 하면 음량을 따로 내리는 안을 낸다. 실제 연주자가 손으로 멈출 수 있다는 말과 섞지 않는다','',['TMP-E-004']),
 P(3,'음높이','VSCO의 단타와 롤은 같은 건반에서 음높이가 반음 안팎 다르게 재어진다. 어느 쪽이 맞게 들리는지는 듣기 전에는 모른다.','단타와 롤을 이어 쓰는 자리에 표시한다. 음높이를 스스로 고치지 않는다','청취 전',['TMP-E-002']),
 P(4,'세기','VSCO 단타는 38번과 57번에서 속도층이 바뀔 때 14 dB, 23 dB 뛴다.','점점 세게 하는 자리에 표시한다','',['TMP-E-003']),
 P(5,'말렛','어느 음원도 말렛의 종류를 밝히지 않는다. 음원 안에서 말렛을 고를 수 없다.','말렛을 바꾸라는 지시는 소리로 들리지 않는다고 알린다','',['TMP-P-004'])]
d={k:base[k] for k in('schema','date','status','levels','nature','about','modes')}
d.update(instrument='timpani',profile_id='profile.timpani.modern_pedal',patch=None,settings=dict(single='북 한 대에서 생기는 일',set='한 사람이 여러 대를 쓸 때'),defaults=dict(application_first='배포 데이터(timpani_approved.json)의 application이 이 규칙보다 먼저다. 동시 발음은 application.polyphony.voices를 따른다',pitch='음은 모두 나는 음(MIDI 번호)이다',hard='강제 규칙은 없다. 낼 수 없는 음을 가를 음역이 승인되지 않았기 때문이다'),rules=rules,unconfirmed=un,patch_rules=dict(patch='VSCO 2 CE Timpani, TimpaniRolls',kind='음원의 이야기. 실제 팀파니의 규칙과 섞지 않는다',measured_in='docs/ike/timpani/patch',rules=pr))
dump=lambda o,f:json.dump(o,open(f,'w'),ensure_ascii=False,indent=1); dump(d,'docs/ike/timpani/composition_rules.json')
for a,b in(('Timpani','vsco_hit_pf_pe'),('TimpaniRolls','vsco_roll_pf_pe'),('tp_vsco_hit',)*2,('tp_vsco_roll',)*2,('tp_vcsl_t2',)*2,('tp_fluidr3',)*2,('tp_musescore',)*2,('tp_timgm',)*2,('gap','vsco_hit_gap')): shutil.copy(M+a+'.json',O+b+'.json')
if Path(M+'export.json').exists(): shutil.copy(M+'export.json',O+'vsco_hit_export.json')
T={n:json.load(open(O+f'tp_{n}.json')) for n in('vsco_hit','vsco_roll','vcsl_t2','fluidr3','musescore','timgm')}
def pc(i,l,s,m,lim=''): return dict(id=f'TMP-{l}-{i:03}',layer=dict(P='patch',E='engine')[l],statement=s,measured_in=m,limits=lim)
hit,roll='tp_vsco_hit.json','tp_vsco_roll.json'
cl=[pc(1,'P','VSCO Timpani.sfz와 TimpaniRolls.sfz의 소리 나는 건반은 36~60번이다. 북 다섯 대의 녹음(건반 42·46·49·52·54)을 최대 6반음 옮겨 쓴다.',['vsco_hit_pf_pe.json','vsco_roll_pf_pe.json'],'실제 팀파니의 음역이 아니다'),
 pc(2,'P','단타는 샘플 28개, 롤은 10개이고 파일이 따로다. 단타는 두 번 가운데 하나씩 번갈아 나는 변주(라운드 로빈 2)가 있고 롤은 변주가 없다.',['vsco_hit_pf_pe.json','vsco_roll_pf_pe.json']),
 pc(3,'P','VCSL Timpani 1의 WAV 40개 가운데 25개는 VSCO와 같은 파일이다. Timpani 2는 WAV 204개가 34묶음(세기 셋, 변주 둘)으로 있고 SFZ가 없다.',['tp_vcsl_t2.json'],'묶음 이름의 글자가 무엇을 뜻하는지 밝힌 글이 없다'),
 pc(4,'P','VSCO와 VCSL의 팀파니 파일 이름에는 단타(Hit)와 롤(Roll)만 있고 말렛, 치는 자리, 댐핑, 글리산도의 이름이 없다. 이런 샘플이 있는지는 미확인이다.',['vsco_hit_pf_pe.json'],'소리로 짐작하지 않았다'),
 pc(1,'E','VSCO 두 패치는 36~60번이 모두 소리 나고, 발음은 중앙값 2.7 ms(단타)와 3.2 ms(롤)에 시작한다.',['vsco_hit_pf_pe.json','vsco_roll_pf_pe.json']),
 pc(2,'E','VSCO의 음높이는 판정하지 못했다. 41~57번의 17건반 가운데 15건반에서 두 방법이 어긋났다. 이웃한 봉우리로 보면 롤은 건반의 음에서 -65~+55센트, 단타는 41~52번에서 -55~+81센트 떨어져 있고 53~57번 단타에는 가까운 봉우리가 없다.',[hit,roll],'가장 큰 봉우리가 음높이라는 보장이 없다. 두 방법이 맞은 49·50번은 문턱으로 FAIL이지만 단타의 값(+729센트쯤)은 5도 위 진동을 읽은 것일 수 있다'),
 pc(3,'E','세기를 올리면 두 패치 모두 커지고 밝아진다. 다섯 건반의 중심 주파수 비는 단타 1.14~2.96배, 롤 1.27~1.75배다. 단타는 속도층이 바뀌는 곳에서 38번 14.0 dB, 57번 22.7 dB 뛴다.',[hit,roll,'vsco_hit_pf_pe.json'],'단타 42번이 1.14배라 문턱 1.2배에 못 미쳐 "부분"이다'),
 pc(4,'E','건반을 떼고 0.5~1.0초 뒤의 크기는 누르고 있을 때보다 단타 4.2~4.5 dB, 롤 48~49 dB 작다. 단타는 건반을 떼어도 거의 그대로 울린다.',[hit,roll],'손으로 막을 누르는 댐핑의 소리와 같다고 말하지 않는다'),
 pc(5,'E','단타를 끝까지 누르면 20 dB 주는 데 0.6~0.9초, 40 dB 주는 데 2.0~2.9초 걸린다. 롤 녹음은 끝까지 누르면 11~18초 이어진다.',[hit,roll],'이 녹음의 값이다. 실제 팀파니 전체의 감쇠 시간이 아니다'),
 pc(6,'E','롤은 2~3초의 크기가 앞 구간에서 1.5 dB 안에 머물러 이어지는 소리다. 단타는 같은 구간에서 15~26 dB 준다. 단타를 1초에 12번씩 24번 쳐도 빠지는 음은 없다.',[hit,roll],'빠른 단타가 롤 녹음처럼 들린다는 뜻이 아니다'),
 pc(7,'E','두 음, 세 음, 네 음을 함께 내면 따로 낸 소리의 합과 같다(차이 -145 dB 아래). 울리는 같은 건반을 다시 치면 합과 달라진다(단타 -24.8 dB, 롤 -6.1 dB). TP-08은 이 때문에 FAIL이다.',[hit,roll],'엔진이 같은 건반의 앞 소리를 떼는 처리일 수 있다. 원인은 확인하지 않았다'),
 pc(8,'E','같은 연주를 두 번 렌더하면 비트까지 같다. 여섯 가운데 렌더한 음원 다섯 모두 그렇다.',[f'tp_{n}.json' for n in('vsco_hit','vsco_roll','fluidr3','musescore','timgm')]),
 pc(9,'E','이웃 건반의 크기 차는 단타 최대 2.4 dB, 롤 최대 5.5 dB(52~53번)다.',[hit,roll],'velocity 100'),
 pc(10,'E','피치 벤드를 끝까지 올리면 두 패치 모두 약 2반음 오른다. 롤 42번은 176센트로 재어졌다.',[hit,roll],'페달 글리산도와 같은 소리라고 말하지 않는다'),
 pc(11,'E','GM 음원 셋(FluidR3, MuseScore General Lite, TimGM6mb의 47번)은 변주가 없고 롤 샘플이 따로 있는지 확인하지 않았다. 세 음원의 음높이도 두 방법이 어긋나 판정하지 못했다.',['tp_fluidr3.json','tp_musescore.json','tp_timgm.json'])]
dump(dict(schema='ike.timpani_patch_claims.v1',date='2026-12-24',status='측정값. 청취 미실시',note='실제 팀파니에 있는 연주법이 음원에 있다고 보지 않는다',license='VSCO 2 CE와 VCSL의 LICENSE 파일이 CC0 1.0이다',sources=dict(vsco='6dd651d55dde97fd4028699be9d4481f26917891 (SFZ 브랜치)',vcsl='c1ea7bcc3c7309650ab0da9d15c9cd1fbc4a4c7e'),results={n:{k:v['result'] for k,v in T[n]['tests'].items()} for n in T},claims=cl),O+'patch_claims.json')
