import json,copy
b=json.load(open('docs/ike/violin/blind_questions.json')); W={q['id']:q['words'] for q in b['questions']}
D='2026-12-24'
def make(inst,kr,p,low,cl,other,extra):
    L=low
    Q=[('T1','개방현은 몇 개이고 각각 어떤 음인가? 바이올린과 어떤 관계라고 하는가?',["\\btun(ed|ing)\\b","open strings?",L['open'],"perfect fifths?|fifth (below|lower)|octave (below|lower)"]),
    ('T1','가장 낮은 음은 무엇인가?',["lowest (note|pitch|string)","\\brange\\b",L['low']]),
    ('T1','가장 높은 음은 무엇인가? 보통 쓰는 범위, 관현악에서 권하는 범위, 독주자의 범위, 물리적으로 가능한 범위를 자료가 나누면 나누어 적는다',["highest (note|pitch)","\\brange\\b","\\b[A-G][5-7]\\b","upper (limit|register|range)"]),
    ('T1','악보에 적힌 음과 나는 음은 어떤 관계인가? 어떤 음자리표를 언제 쓰는가?',["transpos","(alto|treble|bass|tenor) clef","\\bclefs?\\b","sounds? as written|concert pitch|at pitch"]),
    ('T1',W and '활로 그을 때 동시에 몇 음을 낼 수 있는가? 둘, 셋, 넷을 자료가 어떻게 구별하고 어떤 단서를 다는가?',W['V05']),
    ('T2','겹음을 만들 때 음을 현에 어떻게 나누는가? 어떤 음정이 쉽고 어려우며, 할 수 없다고 하는 조합은 무엇인가? 개방현이 끼면 무엇이 달라지는가?',W['V06']),
    ('T2','한 포지션에서 손가락은 어떤 음정을 덮는가? 손가락 간격, 늘리기, 어느 손가락 사이가 반음이나 온음인지에 관해 무엇이라 하는가? 바이올린과 다르다고 하는 점은?',W['V07']+["semitone|half[- ]?step|farther apart|further apart|spacing"]),
    ('T2','포지션은 무엇을 뜻하는가? 포지션을 바꾸는 것과 높은 포지션은 무엇이 어렵다고 하는가?'+(' 엄지 포지션은 언제 어떻게 쓰는가?' if inst=='cello' else ''),W['V08']+(["thumb"] if inst=='cello' else ["thumb|clef"])),
    ('T2','현마다 음색과 성격이 어떠하다고 하는가? 음역에 따라서는? 특정 현으로 연주하라는 지시는?',["(C|G|D|A)[- ]string","\\bsul [CGDA]\\b","\\b(bright|dark|brilliant|warm|rich|nasal|mellow|rough|thin)\\b"]),
    ('T2','현을 옮기거나 건너뛰는 것, 개방현의 소리와 쓰임, 개방현의 비브라토에 관해 무엇이라 하는가?',W['V10'][:2]+W['V11']),
    ('T2','비브라토는 어떻게 만들고 빠르기와 폭은 어떠하다고 하는가? 악기마다 다르다고 하는가?',W['V12']),
    ('T2','셈여림을 무엇이 정하는가? 활의 길이와 무게, 한 활에 담을 수 있는 시간은 다른 현악기와 어떻게 다르다고 하는가?',W['V13']+["seconds|shorter bow|bow is (shorter|heavier)|bows are"]),
    ('T2','레가토, 데타셰, 마르텔레, 스타카토, 스피카토는 어떻게 연주하는가? 올림활과 내림활은 무엇이 다르고 언제 쓰는가?',["\\bslur|legato",*W['V15'][:3],"spiccato|off[- ]the[- ]string","\\b(up|down)[- ]?bow"]),
    ('T2','피치카토는 어떻게 하고 울림은 어떠하다고 하는가? 화음 피치카토, 왼손, 스냅 피치카토, 빠르기는?',W['V17']+["reson"]),
    ('T2','트레몰로에는 어떤 종류가 있고 어떻게 하는가? 손가락 트레몰로의 음정 제약은?',W['V18']),
    ('T2','하모닉스에는 어떤 종류가 있는가? 자연 하모닉스의 마디와 나는 음, 인공 하모닉스의 손가락 간격과 나는 음, 할 수 없거나 믿을 수 없다고 하는 것은?',W['V19']+["touch[- ](4|5|fourth|fifth|third)"]),
    ('T2','글리산도와 포르타멘토는 어떻게 하고 어떤 제약이 있는가?',W['V20']),
    ('T2','셋이나 네 음의 화음은 실제로 어떻게 울리는가?',W['V21']),
    ('T2','독주와 합주, 관현악, 실내악에서 어떤 역할을 하고 어떻게 쓰는가? 인원, divisi, 어렵거나 민첩하다는 평가는?',["divisi|div\\.","\\bsection\\b","\\bsolo","\\b(agil|difficult|challeng|expressive|idiomatic)\\w*",inst+"s\\b"]),
    ('T2','술 폰티첼로, 술 타스토, 콜 레뇨, 약음기에 관해 무엇이라 하는가?',W['V25']),
    ('T3',f'몸통과 줄의 길이, 구조, 쥐는 자세는 어떠한가? {other}과 물리적으로 무엇이 다르다고 하는가?',["\\b(cm|mm|inches|centimet\\w+)\\b","body length|string length|larger|bigger|thicker|heavier","endpin|end pin|spike|chin|shoulder|knees","famil(y|ies)"])]
    d=copy.deepcopy({k:v for k,v in b.items() if k!='questions'})
    d.update(instrument=inst,profile_id=f'profile.{inst}.modern_acoustic',date=D,subject=f'현대 표준 어쿠스틱 {kr}(네 줄, 표준 조율, 현대 활). 바로크·전기·다섯 줄·축소 크기·변칙 조율은 답에 그 종류를 적고 섞지 않는다. {other} 이야기는 {kr}의 답이 아니다. 악기군 전체를 말하는 문장은 about을 family로 적는다.')
    d['snippets']['per_question']=9
    d['questions']=[dict(id=f'{p}{n+1:02}',tier=t,ask=a,words=w) for n,(t,a,w) in enumerate(Q)]
    json.dump(d,open(f'docs/ike/{inst}/blind_questions.json','w'),ensure_ascii=False,indent=1); print(inst,len(Q))
import os
for i in('viola','cello'): os.makedirs(f'docs/ike/{i}',exist_ok=True)
make('viola','비올라','A',dict(open=r"\bC3\b|\bA4\b|C,? ?G,? ?D,? ?(and )?A\b",low=r"\bC3\b|C below middle"),0,'바이올린',0)
make('cello','첼로','C',dict(open=r"\bC2\b|\bA3\b|C,? ?G,? ?D,? ?(and )?A\b",low=r"\bC2\b|two octaves below"),0,'바이올린·비올라',0)
for i,k in(('viola','비올라'),('cello','첼로')):
    f=f'docs/ike/{i}/blind_questions.json';s=open(f).read(); d=json.loads(s)
    d['rules']=[r.replace('violin(바이올린을',f'{i}({k}를').replace('문서가 바이올린 문서라도',f'문서가 {k} 문서라도') for r in d['rules']]
    json.dump(d,open(f,'w'),ensure_ascii=False,indent=1)
