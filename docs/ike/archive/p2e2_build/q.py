import json,copy,re,shutil,sys
from pathlib import Path
sys.path.insert(0,'docs/ike/tools'); from ike_snippets import windows
base=json.load(open('docs/ike/piano/blind_questions.json')); BR=[r for r in base['rules'] if 'about을' not in r]
VAR=dict(trombone="tenor(F 밸브 없는 테너), tenor_f(F 밸브 있는 테너), bass(베이스), unspecified(종류를 밝히지 않은 트롬본), alto, valve(밸브 트롬본), brass(금관 전체), other",tuba="cc(C 튜바), bbb(B♭ 튜바), f(F 튜바), eb(E♭ 튜바), unspecified(종류를 밝히지 않은 튜바), euphonium(유포늄·테너 튜바), brass(금관 전체), other")
NM=dict(trombone='트롬본',tuba='튜바')
def Q(i):
    n=NM[i]; t=i=='trombone'
    q=[('T1',f'기본으로 쓰는 {n}은 무슨 조이고, 적은 음은 나는 음과 어떤 관계인가? 음자리표에 따라 다른가? 다른 조나 다른 방식으로 적는 경우는?',["transpos","sounds?\\b[^.]{0,60}(lower|higher|written|below|above)","concert pitch|written (pitch|note)","treble clef|bass clef|old notation|key signature"]),
     ('T1','보통 쓰는 음역은 어디까지인가? 적는 음인지 나는 음인지 자료가 밝히는가? 자료마다 다르면 모두 적는다.',["\\brange\\b","lowest|highest","[A-G][♭#♯b]?[1-6]\\b[^.]{0,40}(to|through|–|-)"]),
     ('T1','극단적인 음역(아주 높거나 낮은 음, 페달 톤)은 어디까지이고 누가 낼 수 있다고 하는가?',["pedal","extreme|upper register|high register|above (high|the)","professional|advanced|virtuos|jazz|lead"]),
     ('T1','한 악기로 두 음 이상을 함께 내는 것에 관해 무엇이라 하는가(멀티포닉스, 노래하며 불기 포함)? 한 번에 한 음이라고 직접 말하는 자료가 있는가?',["multiphonic|chords?\\b","(one|two|single|more than one) notes? (at|simult)","sing|hum|monophon|simultaneous"]),
     ('T2','소리는 어떻게 나는가? 입술, 마우스피스, 관, 벨의 몫은? 앙부슈어를 어떻게 설명하는가?',["lips?\\b[^.]{0,60}(vibrat|buzz)","mouthpiece","embouchure","\\bbell\\b"]),
     ('T2','관의 길이는 얼마이고 음높이와 어떤 관계인가? 배음열에서 어떤 음을 내는가?',["(feet|metres|meters|cm|inches|length)","harmonic|overtone|partial","fundamental|resonan"]),
     ('T2','슬라이드의 자리는 몇이고 자리마다 음이 얼마나 달라지는가? 같은 음을 다른 자리에서 낼 수 있는가? 먼 자리로 옮기는 일의 어려움, F 밸브(트리거)가 하는 일은?' if t else '밸브는 몇 개이고 무엇을 하는가? 밸브마다 음이 얼마나 달라지는가? 조합했을 때의 음정 문제와 고치는 법은?',['slide','(first|second|third|fourth|fifth|sixth|seventh|\\d(st|nd|rd|th)) (position|valve)|positions?\\b|valve','trigger|attachment|compensat|semitone|half[- ]step|whole[- ]step|intonation|alternate']),
     ('T2','음역마다 음색과 크기는 어떻게 다른가? 셈여림에 따라 음색이 달라진다고 하는가?',["(low|middle|high|upper|lower) (register|range)","timbre|tone colou?r|bright|brilliant|mellow|warm|dark|brassy","dynamic|\\bloud|soft|fortissimo|pianissimo"]),
     ('T2','숨과 악구에 관해 무엇이라 하는가? 얼마나 오래 이어 불 수 있다고 하는가? 쉬어야 한다는 말은?',["breath|air (supply|stream|flow)","phras|sustain|long notes?","rest\\b|rests\\b|endurance|tir(e|ing)|fatigue|stamina"]),
     ('T2','텅잉은 어떻게 하는가? 스타카토, 더블·트리플 텅잉, 빠른 반복음에 관해 무엇이라 하는가? 빠르기의 한계를 말하는가?',["tongu","staccato|repeated|articulat","double|triple|rapid|fast|agil"]),
     ('T2','레가토와 슬러는 어떻게 하는가? 음 사이에 혀를 쓰는가? 슬라이드가 움직이는 동안의 소리는 어떻게 하는가? 넓은 도약에서 무엇이 어렵다고 하는가?' if t else '레가토와 슬러는 어떻게 하는가? 배음 사이를 옮겨 갈 때, 넓은 도약에서 무엇이 어렵다고 하는가?',['legato|slur','leap|jump|interval|skip','miss|crack|split|accura|difficult|risk|smear']),
     ('T2','트릴은 어떻게 하는가(입술, 밸브, 슬라이드)? 되지 않거나 어려운 트릴은? 셰이크, 트레몰로에 관해 무엇이라 하는가?',['trill','shake|lip trill','tremolo|alternat']),
     ('T2','글리산도는 어떻게 내고 어디까지 이어지는가(슬라이드, 밸브, 배음)? 폴, 벤드, 플러터 텅잉, 비브라토(슬라이드 비브라토 포함)에 관해 무엇이라 하는가?',['gliss|portament|smear|fall|doit|bend|half[- ]valve','flutter','vibrato'])]
    q+=[('T2','약음기는 어떤 종류가 있고 소리가 어떻게 달라지는가? 끼우고 빼는 데 시간이 얼마나 필요하다고 하는가? 악보에 어떻게 적는가?',['\\bmut(e|es|ed|ing)\\b','straight|cup|harmon|bucket|plunger|wah|sordin|senza','time|seconds|bars|insert|remov']),
        ('T2','테너 트롬본, F 밸브가 있는 트롬본, 베이스 트롬본, 알토 트롬본은 무엇이 다르고 어디에 쓰는가? 관현악의 기본은 무엇이라 하는가?' if t else '튜바에는 어떤 조와 종류가 있고 어디에 쓰는가? 관현악에서 기본으로 쓰는 조를 직접 말하는가? 나라와 자리에 따라 다른가?',['tenor|bass|alto' if t else '(B♭|Bb|BB|CC|C|F|E♭|Eb|E-flat|B-flat)[^.]{0,15}tuba|key of|keys?\\b','F attachment|trigger|single|double' if t else 'contrabass|bass tuba|euphonium|Wagner|sousaphone','standard|common|usual|orchestra|countr|German|American|French|British']),
        ('T2','관현악과 합주에서는 보통 몇 대를 쓰고 어떻게 나누는가? 트롬본과 튜바가 함께 맡는 일, 독주와 합주의 차이는?',['(one|two|three|four|single)[^.]{0,40}(trombones?|tubas?)','first|second|third|section|trio|chorale','solo|unison|double|ensemble|orchestra']),
        ('T3','어떤 종류의 악기로 분류하고 무엇이라 부르는가?',["(is|are) (a|an)?[^.]{0,40}(brass|aerophone|instrument)","famil|classif","name|called|known as"])]
    return q
IN=dict(trombone='TB',tuba='TU'); sel=sys.argv[1:] or ['trombone','tuba']
pool=json.load(open('docs/ike/common/low_brass_source_pool.json'))['given']; O=Path('build/ike_brass2')
for i in sel:
    d=copy.deepcopy({k:v for k,v in base.items() if k!='questions'})
    d.update(instrument=i,profile_id=dict(trombone='profile.trombone.tenor_no_f_attachment',tuba='profile.tuba.orchestral_key_undecided')[i],date='2026-12-25',subject=dict(trombone='F 밸브가 없는 테너 트롬본',tuba='관현악에서 쓰는 튜바(조는 자료를 보고 정한다)')[i]+'. 다른 종류는 이름을 적고 섞지 않는다.',rules=BR+['근거마다 about을 적는다: '+VAR[i],'음높이를 옮길 때 자료가 적는 음(written)을 말하는지 나는 음(sounding)을 말하는지 basis에 적는다. 자료가 밝히지 않으면 unknown'])
    d['snippets'].update(before=140,after=280,per_question=7,per_group=2,note=d['snippets']['note'].replace('세 곳','두 곳')); d['questions']=[dict(id=f'{IN[i]}{n+1:02}',tier=t,ask=a,words=w) for n,(t,a,w) in enumerate(Q(i))]
    json.dump(d,open(f'docs/ike/{i}/blind_questions.json','w'),ensure_ascii=False,indent=1)
    oth='tuba' if i=='trombone' else 'trombone'; rx={'trombone':r'trombon','tuba':r'\btuba'}[i]
    P0=[s for s in pool if s[i+'_mentions'] or (s['brass_mentions'] and not s[oth+'_mentions'])]
    T={s['stem']:re.sub(r'\s+',' ',(O/'txt'/f"{s['stem']}.txt").read_text().replace('\u00a0',' ')).strip() for s in P0}; GR={s['stem']:s['origin_group'] for s in pool}; TM={s['stem']:s[i+'_mentions'] for s in pool}
    c=d['snippets']; out=['# 발췌 묶음','질문마다 정해 둔 낱말로 찾은 곳이다. 파일 이름이 출처다. 더 필요하면 texts/에서 Grep으로 찾는다.'];log={}
    for x in d['questions']:
        P=[re.compile(w,re.I) for w in x['words']]; H=[]
        for k,t in T.items():
            for w in windows(t,P,c['before'],c['after']):
                if TM[k]*10000>len(t)*8 or re.search(rx+'|brass',t[max(0,w[0]-500):w[1]+500],re.I): H.append((-w[2],k,w))
        G={}
        for s,k,w in sorted(H,key=lambda h:(h[0],-TM[h[1]]/len(T[h[1]]),h[1],h[2][0])): G.setdefault(GR[k],[]).append((k,w))
        pick=[]
        for r in range(c['per_group']):
            for g in sorted(G,key=lambda g:(-(G[g][r][1][2] if len(G[g])>r else 0),g=='wikipedia',g)):
                if len(G[g])>r and len(pick)<c['per_question']: pick.append(G[g][r])
        out+=['',f"## {x['id']} {x['ask']}"]+[f"[{k}] …{T[k][a:min(b,a+650)]}…" for k,(a,b,_) in sorted(pick)]
        log[x['id']]=dict(found=len(H),given=len(pick),groups={g:len(v) for g,v in G.items()},given_files=sorted({k for k,_ in pick}))
    s='\n'.join(out); json.dump(dict(schema='ike.snippet_log.v1',files_searched=len(T),chars_given=len(s),by_question=log),open(f'docs/ike/{i}/blind_snippet_log.json','w'),ensure_ascii=False,indent=1)
    b=O/f'in_{i}'; shutil.rmtree(b,ignore_errors=True); (b/'texts').mkdir(parents=True)
    for k,t in T.items(): (b/'texts'/f'{k}.txt').write_text(re.sub(r'(?<=[.!?]) ','\n',t))
    (b/'snippets.md').write_text(s); shutil.copy(f'docs/ike/{i}/blind_questions.json',b/'blind_questions.json')
    p=open('docs/ike/prompts/blind_timpani.txt').read()
    a=p.index('파일 이름의 앞부분이 단체다'); e=p.index('\n',a)
    p=p[:a]+'파일 이름의 앞부분이 단체다: yam(Yamaha), phil·hug(Philharmonia, 같은 단체), tor·torall(Extreme Orchestration 등), tormod_om(Orchestre Métropolitain), vsl(음원 제작사), hyp(HyperPhysics), st(Stevens), wiki(백과).'+p[e:]
    p=p.replace('"T01"',f'"{IN[i]}01"').replace('drum|set|general|model|historical|other','|'.join(re.findall(r'(\w+)(?:\([^)]*\))?(?:, |$)',VAR[i]))).replace('"note": ""','"basis": "written|sounding|unknown|", "note": ""').replace('모두 10번까지','모두 8번까지')
    Path(f'docs/ike/prompts/blind_{i}.txt').write_text(p); print(i,len(T),len(s),{k:v['given'] for k,v in log.items()}); print(p[-420:])
