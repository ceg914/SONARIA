import json,copy
from pathlib import Path
T=json.load(open('docs/ike/timpani/composition_rules.json')); L={}
for i in('trombone','tuba'):
    for c in json.load(open(f'docs/ike/{i}/research.json'))['claims']: L[c['id']]=c
VS='VSCO 2 CE(CC0 1.0, SFZ 브랜치 6dd651d)'; D='2026-12-25'
def patch(i,rows):
    P=f'docs/ike/{i}/patch/'; out=[];n={'patch':0,'engine':0}
    for lay,st,files,lim in rows:
        n[lay]+=1; out.append(dict(id=f"{'TBN' if i=='trombone' else 'TUB'}-{'P' if lay=='patch' else 'E'}-{n[lay]:03}",layer=lay,statement=st,measured_in=files,limits=lim)); assert all(Path(P+f).exists() for f in files),files
    json.dump(dict(schema='ike.brass_patch_claims.v1',date=D,status='측정값. 청취는 아직 하지 않음',note='실제 악기에 있는 연주법이 음원에 있다고 보지 않는다. 악기 지식의 근거로도 쓰지 않는다',license='VSCO 2 CE의 LICENSE 파일이 CC0 1.0이다',sources=dict(vsco='6dd651d55dde97fd4028699be9d4481f26917891 (SFZ 브랜치)'),results=sorted(p.name for p in Path(P).glob('*.json') if p.name!='patch_claims.json'),claims=out),open(P+'patch_claims.json','w'),ensure_ascii=False,indent=1); print(i,'음원 주장',len(out))

T3=['tb_sus.json','tb_vib.json','tb_stac.json']; U3=['tu_sus.json','tu_stac.json','tu_ks.json']; TT=['bp_tb_sus.json','bp_tb_vib.json']
patch('trombone',[
('patch','VSCO의 트롬본은 SFZ 세 개다. 지속음, 비브라토 지속음, 스타카토. 폴더 이름이 Tenor Trombone이다. 키스위치는 없다. F 밸브가 있는 악기인지, 연주자가 몇인지는 파일에 적혀 있지 않다.',T3,'파일 이름과 규정에서 읽은 것이다'),
('patch','건반 범위는 지속음 34~65번, 비브라토 41~67번, 스타카토 34~70번이다. 녹음 하나를 지속음은 최대 3반음, 비브라토는 4반음, 스타카토는 5반음 옮겨 쓴다.',T3,'실제 트롬본의 음역이 아니다. 지속음은 B♭4(70)까지 가지 않는다'),
('patch','지속음의 기준 녹음에 37번(C♯2)과 39번(E♭2)이 있다. F 밸브 없는 테너에는 없는 음이다(TBN-I-006). 녹음한 악기가 기본 프로필과 다를 수 있다.',['tb_sus.json'],'SFZ의 기준 음 번호로 본 것이다. 어떤 악기인지 적은 글은 없다'),
('patch','루프가 없다. 스타카토에만 같은 음의 변주가 둘 있고(무작위) 나머지는 하나다. 약음기, 글리산도, 트릴, 플러터, 레가토는 파일 이름에 없다.',T3,'이름에 없다는 뜻이다. 소리로 확인한 것이 아니다'),
('engine','음높이는 지속음이 평균율에서 0.7센트, 비브라토가 6.1센트 안이다. 스타카토의 짧은 음은 최대 20.4센트다.',T3,'velocity 100의 값이다. 짧은 음은 계산이 약해 판정하지 않는다'),
('engine','지속음은 끝까지 눌러도 4.7~7.0초, 비브라토는 5.3~6.9초 뒤 녹음이 끝난다.',['tb_sus.json','tb_vib.json'],'세 건반의 값이다. 녹음의 길이이고, 연주자가 한 숨에 불 수 있는 시간이 아니다'),
('engine','발음 시작은 velocity 100에서 중앙값이 지속음 17.8 ms, 비브라토 7.1 ms, 스타카토 13.7 ms다.',T3,'가장 큰 값의 -20 dB에 닿는 때다. 지속음은 음에 따라 3.6~36.4 ms다'),
('engine','지속음은 세기를 올리면 음색이 함께 바뀐다. velocity 120의 중심 주파수가 20의 1.19~2.79배다. 비브라토는 다섯 건반에서 모두 1.0배로 크기만 바뀐다. 스타카토는 1.04~2.88배다.',['bp_tb_sus.json','bp_tb_vib.json','bp_tb_stac.json'],'다섯 건반에서 쟀다'),
('engine','세게 칠수록 작아지는 자리가 있다. 지속음의 36번은 velocity 63에서 10.1 dB 작아지고, 스타카토의 36·52번은 최대 3.8 dB 거꾸로 간다.',['tb_sus.json','tb_stac.json'],'명세가 고른 세 건반의 값이다. 지속음의 것은 SFZ 규정에서 온다'),
('engine','이웃 건반의 크기 차는 최대 지속음 5.7 dB(37~38번), 비브라토 6.8 dB(56~57번), 스타카토 10.1 dB(43~44번)다.',T3,'velocity 100. 스타카토는 변주에 따라 달라진다'),
('engine','누르는 동안 CC11과 CC7은 크기만 바꾸고(127에서 40으로 20.1 dB) CC1은 반응이 없다. 두 음을 겹쳐도 레가토나 글리산도로 이어지지 않고 두 소리가 겹칠 뿐이다.',TT,'지속음과 비브라토의 값이다. 스타카토는 짧아서 판정하지 않는다'),
('engine','비브라토는 비브라토 패치에만 녹음돼 있다. 녹음 12개 중 4개에서만 뚜렷하게 재었고 중앙값은 1초에 4.8번, ±12.1센트다. 나머지 8개는 분명하지 않다. 지속음 31개에서는 없었다.',['tb_vib_vib.json','tb_sus_vib.json'],'원본 WAV의 값이다'),
('engine','GM 음원의 57번(Trombone)은 FluidR3와 TimGM6mb 모두 눌러 있는 동안 소리가 이어진다. TimGM6mb는 세기를 바꿔도 음색이 그대로다.',['bp_fluidr3_57.json','bp_timgm_57.json'],'비교용이다. 어떤 트롬본인지 적혀 있지 않다'),
])
patch('tuba',[
('patch','VSCO의 튜바는 SFZ 세 개다. 지속음, 스타카토, 둘을 키스위치로 묶은 것. 키스위치는 84번(지속음, 처음 상태)과 85번(스타카토)이다. 튜바의 조와 연주자 수는 파일에 적혀 있지 않다.',U3,'파일 이름과 규정에서 읽은 것이다'),
('patch','건반 범위는 세 패치 모두 29~62번이다. 녹음 하나를 지속음은 최대 2반음, 스타카토는 5반음 옮겨 쓴다.',U3,'실제 튜바의 음역이 아니다. D1(26)과 F4(65)까지 가지 않는다'),
('patch','루프가 없다. 스타카토에는 차례로 도는 변주가 넷 있고 지속음은 하나다. 약음기, 트릴, 플러터, 글리산도, 레가토는 파일 이름에 없다.',U3,'이름에 없다는 뜻이다. 소리로 확인한 것이 아니다'),
('engine','지속음은 29~31번이 평균율보다 22.7~25.1센트 낮고 나머지는 20센트 안이다. 스타카토는 짧아서 계산이 약하다. 여섯 건반이 20센트를 넘었고 가장 큰 값은 30번의 66.8센트다. 29번과 33번은 두 계산법이 어긋났다.',['tu_sus.json','tu_stac.json'],'velocity 100의 값이다. 스타카토의 값은 실제로 들리는 음높이와 다를 수 있어 청취로 확인한다'),
('engine','지속음은 끝까지 눌러도 3.5~5.2초 뒤 녹음이 끝난다.',['tu_sus.json'],'세 건반의 값이다. 녹음의 길이이고, 연주자가 한 숨에 불 수 있는 시간이 아니다'),
('engine','발음 시작은 velocity 100에서 중앙값이 지속음 30.6 ms, 스타카토 17.8 ms다.',['tu_sus.json','tu_stac.json'],'가장 큰 값의 -20 dB에 닿는 때다. 지속음은 음에 따라 0.9~40.2 ms다'),
('engine','지속음은 세기를 올리면 음색이 함께 바뀐다. velocity 120의 중심 주파수가 20의 1.35~3.22배다. 스타카토는 0.86~1.81배로 건반마다 다르다. 32번은 오히려 어두워진다.',['bp_tu_sus.json','bp_tu_stac.json'],'다섯 건반에서 쟀다'),
('engine','세게 칠수록 작아지는 자리가 있다. 층이 바뀔 때 스타카토는 velocity 63에서 2.7~7.8 dB, 지속음의 59번은 velocity 84에서 4.9 dB 작아진다.',['tu_sus.json','tu_stac.json'],'명세가 고른 세 건반의 값이다'),
('engine','이웃 건반의 크기 차는 최대 지속음 11.0 dB(59~60번), 스타카토 7.3 dB(36~37번)다.',['tu_sus.json','tu_stac.json'],'velocity 100의 값이다'),
('engine','누르는 동안 CC11과 CC7은 크기만 바꾸고(127에서 40으로 20.1 dB) CC1은 반응이 없다. 두 음을 겹쳐도 레가토로 이어지지 않고 두 소리가 겹칠 뿐이다.',['bp_tu_sus.json'],'지속음의 값이다. 스타카토는 짧아서 판정하지 않는다'),
('engine','GM 음원의 58번(Tuba)은 FluidR3와 TimGM6mb 모두 눌러 있는 동안 소리가 이어지고, 세기를 바꿔도 음색이 그대로다.',['bp_fluidr3_58.json','bp_timgm_58.json'],'비교용이다. 튜바의 조가 적혀 있지 않다'),
])
SH='표시만 한다'; FR='그대로 둔다. 표시만 단다'
def build(i,R,PR,U,note):
    X='TBN' if i=='trombone' else 'TUB'; d={k:copy.deepcopy(T[k]) for k in('schema','levels','nature','about','modes')}
    d.update(date=D,status=T['status'],instrument=i,profile_id=L[f'{X}-I-001'] and json.load(open(f'docs/ike/{i}/research.json'))['profile_id'],patch=None,settings=dict(solo='혼자 연주할 때',section='같은 악기 여럿이 함께일 때',any='둘 다'),
     defaults=dict(application_first=f'배포 데이터({i}_approved.json)의 application이 이 규칙보다 먼저다. 동시 발음은 application.polyphony.voices를 따른다',pitch=note,hard='강제 규칙은 없다. 음역의 끝은 특수 주법이나 연주자에 따라 넘을 수 있고, 시간의 한계는 승인된 숫자가 없다',numbers='한 숨의 길이, 텅잉의 빠르기, 약음기를 바꾸는 시간, 쉬는 길이는 숫자를 넣지 않는다. 근거가 한 단체뿐이거나 없다',techniques='application.techniques의 미확인은 "이 음원에서 되는지 확인되지 않음"이다'))
    d['rules']=[dict(id=f'{X}-R-{n+1:02}',topic=t,rule=r,enforcement='advisory',layers=sorted({L[f'{X}-I-{c:03}']['layer'] for c in cs}),claims=[f'{X}-I-{c:03}' for c in cs],ai_action=a,nature=na,about='instrument',modes=dict(realistic=re,free=FR),setting=se,**({'note':no} if no else {}),**({'calculator':ca} if ca else {})) for n,(t,r,cs,a,na,re,se,no,ca) in enumerate(R)]
    pc={c['id']:c for c in json.load(open(f'docs/ike/{i}/patch/patch_claims.json'))['claims']}
    d['patch_rules']=dict(patch='VSCO 2 CE',kind='음원의 이야기. 실제 악기의 규칙과 섞지 않는다',measured_in=f'docs/ike/{i}/patch',rules=[dict(id=f"{X[:2]}P-R-{n+1:02}",topic=t,rule=r,enforcement='advisory',layers=sorted({pc[f'{X}-{c}']['layer'] for c in cs}),claims=[f'{X}-{c}' for c in cs],ai_action=a,nature='sound',about='patch',modes=dict(realistic='표시만 한다. 실제 악기의 한계라고 말하지 않는다',free='막지 않는다. 표시만 한다'),setting='any') for n,(t,r,cs,a) in enumerate(PR)])
    d['unconfirmed']=[dict(topic=t,enforcement='none',why=w,claims=[f'{X}-I-{c:03}' for c in cs],if_user_asks=q) for t,w,cs,q in U]
    json.dump(d,open(f'docs/ike/{i}/composition_rules.json','w'),ensure_ascii=False,indent=1); print(i,'규칙',len(R),len(PR))
SRCQ='출처를 붙여 알린다'

SRCQ='출처를 붙여 알린다'
build('trombone',[
('기보와 소리','트롬본은 나는 음을 그대로 적는다. 옮겨 적지 않는다.',[1],'영국 브라스밴드 악보라면 B♭ 이조 기보인지 묻는다','notation','악보에 그대로 적는다','any',None,None),
('F 밸브 없이 없는 음','B1~E♭2(35~39)는 기본 프로필(F 밸브 없는 테너)에 없는 음이라고 알린다.',[6,3,11],'F 밸브가 있는 악기나 베이스 트롬본을 쓰는지 묻는다. 스스로 옥타브를 옮기지 않는다','uncommon','표시하고 확인을 받는다','any','F 밸브가 있으면 C2까지 이어진다(TBN-I-012). B1은 그래도 쉽지 않다고 TOR가 적는다','zone'),
('페달 톤','B♭1과 그 아래 음은 페달 톤이라고 표시한다. G1보다 낮으면 테너에서 까다롭다고 알린다.',[7],'한 음씩 천천히 쓰는 안을 낸다','uncommon',SH,'any','A1·A♭1도 페달 톤이다. G1 아래가 까다롭다는 것은 TOR의 말이다','zone'),
('높은 음','B♭4(70)보다 높은 음에는 주자에 따라 다르다고 표시한다. 위끝을 정해 막지 않는다.',[5],'누가 연주하는지 묻는다','uncommon',SH,'any','위끝의 숫자는 자료마다 달라 보류다(TBN-I-004)','zone'),
('슬라이드 글리산도','두 음이 한 배음 안에 있고 증4도(반음 6개)를 넘지 않을 때만 끊기지 않는 글리산도라고 알린다.',[25,11],'계산기로 이을 수 있는 배음과 자리를 보여 준다. 안 되면 흉내로 처리하는 방법을 알린다','physical',SH,'any','같은 배음이 없는 좁은 음정도 안 된다. TOR는 D♯3-F♯3을 예로 든다','slide_gliss'),
('안 되는 글리산도','한 배음에서 안 되는 글리산도는 가까운 음까지 미끄러진 뒤 건너뛰어 흉내 낸다고 알린다.',[26],'그대로 둘지, 되는 음정으로 바꿀지 묻는다','uncommon',SH,'any',None,'slide_gliss'),
('이음줄','이어 불 음에는 슬러를 적는다. 혀를 쓰는지는 정하지 않는다.',[23],'레가토로 들리기를 바라는지 묻고 슬러를 넣는다','notation','악보에 슬러를 적는다','any','레가토에 가벼운 혀를 쓰는지는 자료가 갈려 보류다(TBN-I-022)','same_position'),
('트릴','트릴은 입술 트릴이라고 알린다. 낮은 음역에서는 잘 안 된다고 표시한다.',[24],'음을 높이거나 다른 악기에 주는 안을 낸다','uncommon',SH,'any','경계가 되는 음의 숫자는 없다',None),
('숨','긴 악구에 숨 쉴 자리가 있는지 살핀다. 센 대목일수록 자주 필요하다고 알린다.',[16],'쉴 자리를 제안한다. 몇 초까지라고 말하지 않는다','musical',SH,'solo','합주에서는 두 사람이 엇갈려 쉬는 안을 낼 수 있지만 그 근거 주장은 없다. 제안으로만 둔다','seconds_needed'),
('피로','쉬지 않고 이어지는 파트에는 쉬는 자리를 제안한다.',[18],'다른 파트에 나누는 안을 낸다. 몇 초까지라고 말하지 않는다','musical',SH,'any',None,'seconds_needed'),
('빠른 반복음','빠른 반복음은 더블·트리플 텅잉으로 낼 수 있다고 알린다. 아주 길게 이어지면 어렵다고 표시한다.',[21],'빠르기의 한계 숫자를 말하지 않는다','uncommon',SH,'any',None,'seconds_needed'),
('약음기','약음기는 종류를 적는다. 끼우고 뺄 시간이 악보에 있는지 살피고, 뺄 자리도 적는다.',[32,33],'종류를 묻고 앞뒤에 쉴 자리가 없으면 표시한다. 컵과 스트레이트가 아니면 미리 구해야 할 수 있다고 알린다','notation',SH,'any','10초라는 숫자는 TOR 한 곳의 말이라 규칙에 넣지 않는다','seconds_needed'),
('편성','관현악에서는 세 대를 기본으로 제안한다.',[34],'셋째가 베이스 트롬본인지 묻는다','musical',SH,'section','테너 둘과 베이스 하나는 TOR의 말이다',None)],
[('지속음의 길이','VSCO 지속음은 5~7초쯤에서 녹음이 끝난다. 더 긴 음은 소리가 없어진다.',['E-002','P-004'],'긴 음을 표시하고 음을 다시 시작하거나 루프가 있는 음원을 쓰는 안을 낸다'),
('글리산도','글리산도 샘플이 없다. 음을 겹쳐도 미끄러지지 않는다.',['P-004','E-007'],'악보에는 남기고 이 음원으로는 나지 않는다고 알린다. 피치 벤드로 하는 흉내는 확인하지 않았다'),
('음원의 음역','지속음은 65번 위에 소리가 없다. 스타카토는 70번까지다.',['P-002'],'벗어난 음을 표시한다. 악기의 한계라고 말하지 않는다'),
('기본 프로필에 없는 음','35~39번은 음원에서 소리가 난다. 그래도 F 밸브 없는 테너에는 없는 음이다.',['P-003'],'소리가 난다고 연주할 수 있다고 말하지 않는다'),
('크레셴도','한 음 안의 크레셴도는 CC11로 크기만 바뀐다. 비브라토 패치는 세기를 바꿔도 음색이 그대로다.',['E-007','E-004'],'그대로 쓸지 묻는다'),
('고르지 않은 크기','지속음의 34~37번은 velocity 63에서 갑자기 작아진다.',['E-005'],'그 근처의 세기를 피하는 안을 낸다. 음원 파일은 고치지 않는다')],
[('위끝','B♭4, C5, F5로 갈린다',[4],'갈린다고 답하고 출처를 댄다'),('레가토의 혀','TOR와 Philharmonia가 어긋난다',[22],'갈린다고 답하고 출처를 댄다'),('한 숨에 이어 불 수 있는 시간','초로 적은 자료가 없다',[17],'확인되지 않았다고 답한다'),('한 번에 나는 음의 수','특수 주법으로 두 음을 내는 방법을 설명한 단체가 하나다. 한 음이라고 직접 말한 자료는 없다',[8],'단선율로도 다성으로도 정하지 않는다. 사용자가 적은 화음은 그대로 둔다'),('빠른 악구의 어려움','한 단체뿐이다',[19],SRCQ),('대체 자리','방법을 설명한 비백과 단체가 하나다',[13],SRCQ),('세기에 따른 음색','직접 말한 단체가 하나다',[31],SRCQ),('관현악 테너의 F 밸브','대부분 있다는 말이 한 단체뿐이다',[36],'기본 프로필은 F 밸브 없는 테너라고 밝히고 '+SRCQ)],
'음은 모두 나는 음(MIDI 번호)이다. 트롬본은 적는 음과 같다')
build('tuba',[
('기보와 소리','튜바는 나는 음을 낮은음자리표에 그대로 적는다. 어느 조의 튜바로 부는지는 악보를 바꾸지 않는다.',[1],'브라스밴드 악보라면 이조 기보인지 묻는다','notation','악보에 그대로 적는다','any','기본 조는 미확인이다(TUB-I-002)','fingering'),
('낮은 음','D1(26)보다 낮은 음에는 주자와 악기에 따라 다르다고 표시한다.',[4],'벗어난 음을 표시한다. 스스로 옥타브를 옮기지 않는다','uncommon',SH,'any','B♭0까지 낸다는 자료가 둘 있어 낼 수 없다고 말하지 않는다','zone'),
('높은 음','F4(65)보다 높은 음에는 주자에 따라 다르다고 표시한다. 그 아래라도 높은 음역은 소리가 약해진다고 알린다.',[5,7],'음을 낮추거나 다른 악기에 주는 안을 낸다','uncommon',SH,'any','약해지는 자리는 자료마다 다르다(Stevens F3부터, TOR C4부터)','zone'),
('아주 낮은 음의 빠르기','아주 낮은 음역의 빠른 악구에는 소리가 늦게 나온다고 표시한다.',[8],'음을 높이거나 음 수를 줄이는 안을 낸다. 몇 ms라고 말하지 않는다','uncommon',SH,'any',None,'seconds_needed'),
('숨','숨 쉴 자리를 트럼펫보다 자주 두는지 살핀다.',[16],'쉴 자리를 제안하고 악보에 적는다. 몇 초까지라고 말하지 않는다','musical',SH,'solo','두 배쯤 자주라는 숫자는 TOR의 말이다. 관현악의 튜바는 보통 한 대라 엇갈려 쉴 사람이 없다(TUB-I-032)','seconds_needed'),
('피로','쉬지 않고 이어지는 파트에는 쉬는 자리를 제안한다.',[19],'베이스 트롬본이나 콘트라베이스에 나누는 안을 낸다. 몇 초까지라고 말하지 않는다','musical',SH,'any',None,'seconds_needed'),
('빠른 반복음','빠른 반복음은 더블·트리플 텅잉으로 낼 수 있다고 알린다. 길게 이어지면 지친다고 표시한다.',[21],'빠르기의 한계 숫자를 말하지 않는다','uncommon',SH,'any',None,'seconds_needed'),
('이음줄','이어 불 음에는 슬러를 적는다. 슬러가 없으면 음마다 혀로 시작한다고 알린다.',[20,22],'레가토로 들리기를 바라는지 묻고 슬러를 넣는다','notation','악보에 슬러를 적는다','any',None,None),
('트릴과 트레몰로','낮은 음역의 트릴은 두 음이 뭉개진다고 알린다. 트레몰로는 느리고 효과가 적다고 알린다.',[23,24],'음을 높이거나 다른 악기에 주는 안을 낸다','uncommon',SH,'any','불가능이라고 말하지 않는다',None),
('글리산도','글리산도는 음역에 따라 방법이 다르다고 알린다. 낮은 음역은 하프 밸브, 높은 음역은 배음을 훑는다.',[25],'어떤 소리를 바라는지 묻는다. 고른 반음계 글리산도로 바꿔 주지 않는다','uncommon',SH,'any',None,None),
('플러터','플러터 텅잉은 짧게 쓰는 안을 낸다.',[26],'힘들다는 평을 함께 알린다','uncommon',SH,'any',None,None),
('약음기','약음기는 스트레이트로 적고, 끼우고 뺄 긴 쉼을 둔다. 미리 가져오라고 적는다.',[28,29],'앞뒤에 쉴 자리가 없으면 표시한다. 몇 초라고 말하지 않는다','notation',SH,'any',None,'seconds_needed'),
('편성','관현악에서는 한 대를 기본으로 제안한다.',[32],'대수를 묻는다','musical',SH,'section',None,None)],
[('지속음의 길이','VSCO 지속음은 3.5~5초쯤에서 녹음이 끝난다. 더 긴 음은 소리가 없어진다.',['E-002','P-003'],'긴 음을 표시하고 음을 다시 시작하거나 루프가 있는 음원을 쓰는 안을 낸다'),
('연주법 바꾸기','Tuba-KS에서만 키스위치 84·85번으로 지속음과 스타카토를 바꾼다.',['P-001'],'다른 패치면 트랙을 나누는 안을 낸다'),
('음원의 음역','29번 아래와 62번 위에는 소리가 없다.',['P-002'],'벗어난 음을 표시한다. 악기의 한계라고 말하지 않는다'),
('음정','지속음의 29~31번은 23~25센트 낮다.',['E-001'],'그 음을 길게 쓰면 음정을 확인하라고 알린다. 음원 파일은 고치지 않는다'),
('고르지 않은 크기','59번과 60번 사이에서 크기가 11 dB 달라진다.',['E-006'],'그 경계를 지나는 선율이면 크기를 고르게 하는 안을 낸다'),
('크레셴도와 레가토','한 음 안의 크레셴도는 CC11로 크기만 바뀐다. 음을 겹쳐도 레가토로 이어지지 않는다.',['E-007'],'소리가 악보의 지시와 다르다고 알린다')],
[('기본 조와 운지','관현악의 기본 조를 한 가지로 대는 자료 둘이 없다',[2],'B♭, C, E♭, F를 모두 쓴다고 답하고 갈리는 출처를 댄다. 운지를 만들지 않는다'),('한 숨에 이어 불 수 있는 시간','초로 적은 자료가 없다',[18],'확인되지 않았다고 답한다'),('길고 낮고 센 음','한 단체뿐이다',[17],SRCQ),('한 번에 나는 음의 수','특수 주법을 말한 단체가 하나이고 그 글이 트롬본을 가리킨다. 한 음이라고 직접 말한 자료는 없다',[9],'단선율로도 다성으로도 정하지 않는다. 사용자가 적은 화음은 그대로 둔다'),('가장 민첩한 음역','한 단체뿐이다',[6],SRCQ),('관 길이','자료마다 다르고 조가 밝혀지지 않았다',[14],SRCQ),('세기에 따른 음색','한 단체뿐이다',[31],SRCQ)],
'음은 모두 나는 음(MIDI 번호)이다. 튜바는 적는 음과 같다')

b=json.load(open('docs/ike/common/brass.json')); ADD={1:([9],[10]),2:([10],[11]),3:([],[12]),4:([],[]),5:([20],[20]),6:([16],[16]),7:([31],[31]),8:([32],[30]),9:([18],[19]),10:([22],[22])}
KV=dict(approved='확인',conditional='조건부',held='보류')
OLD={c['id']:c for i in('trumpet','horn') for c in json.load(open(f'docs/ike/{i}/research.json'))['claims']}; OLD.update(L)
WHY={3:'트롬본은 슬라이드로 관 길이를 바꾼다. 밸브 악기의 이야기로 남긴다',4:'트롬본과 튜바에서 직접 말한 자료를 찾지 못했다. 호른도 보류다',10:'트롬본은 레가토에 혀를 쓰는지 자료가 갈린다'}
for c in b['candidates']:
    k=int(c['id'][4:]); old=[x for x in c['claims'] if x[:3] in('TRP','HRN')]; t,u=[f'TBN-I-{x:03}' for x in ADD[k][0]],[f'TUB-I-{x:03}' for x in ADD[k][1]]; c['claims']=old+t+u
    per={n:[OLD[x]['verdict'] for x in c['claims'] if x.startswith(p)] for n,p in dict(trumpet='TRP',horn='HRN',trombone='TBN',tuba='TUB').items()}
    c['status'].update({n:'해당 없음' if k==3 and n=='trombone' else KV[per[n][0]] if per[n] else '자료 없음' for n in('trombone','tuba')})
    c['common']=all(v==['approved'] for v in per.values()); c['why']=WHY.get(k) or ('네 악기에서 모두 승인됐다' if c['common'] else '네 악기 가운데 조건부나 보류가 있다: '+', '.join(f'{KR} {KV[v[0]]}' for (n,v),KR in zip(per.items(),('트럼펫','호른','트롬본','튜바')) if v and v[0]!='approved'))
b.update(schema='ike.family_candidates.v3',status='common_decided',how_to_use='common이 참인 문장만 네 악기의 공통 지식이다. 나머지는 악기마다 따로 본다. 공통 문장도 판정은 각 악기의 주장을 따른다',decided_in='P2-E2. 기준은 IKE_P2E2_TROMBONE_TUBA_PLAN.md에 재기 전에 적었다')
json.dump(b,open('docs/ike/common/brass.json','w'),ensure_ascii=False,indent=1); print('공통',[c['id'] for c in b['candidates'] if c['common']])
