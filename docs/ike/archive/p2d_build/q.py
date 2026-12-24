import json,copy,re,shutil,sys
from pathlib import Path
sys.path.insert(0,'docs/ike/tools'); from ike_snippets import windows
base=json.load(open('docs/ike/piano/blind_questions.json')); R=[r for r in base['rules'] if 'about을' not in r]
Q=[('T1','한 대의 팀파니가 낼 수 있는 음의 범위(폭과 가장 낮은·높은 음)는? 지름(크기)마다 어떻게 다르다고 하는가? 자료마다 값이 다르면 모두 적는다.',["\\b\\d\\d(½|\\.5|-| )?[^.]{0,12}(inch|inches|in\\b|cm|″|\")","(range|compass|interval)[^.]{0,80}(fifth|fourth|sixth|octave|semitone)","perfect fifth","\\b[A-G][♭♯b#]?[2-4]\\b"]),
('T1','여러 대로 이룬 세트 전체의 음역은? 몇 대일 때인가? 자료마다 다르면 모두 적는다.',["(set|pair|four|five|three|two) (of )?(timpani|drums|kettle)","range of|overall range|total range|\\brange\\b","lowest|highest"]),
('T1','적은 음과 나는 음은 어떤 관계인가? 어떤 음자리표와 조표를 쓰는가?',["transpos|concert pitch|sounds? as written","bass clef","key signature|accidental|notat"]),
('T1','한 대에서 동시에 다른 두 음을 낼 수 있는가? 한 사람이 여러 대를 동시에 치는 것, 여러 사람이 치는 것에 관해 무엇이라 하는가? 몇 음까지라고 하는가?',["(two|three|four) (notes|drums|pitches|mallets|sticks|players|timpanists)","simultaneous|at (once|the same time)|chord|double stop","one (note|pitch)|single (note|pitch)"]),
('T2','몸통(케틀)과 막은 무엇으로 만들고 어떻게 생겼는가? 소리는 어떻게 나는가?',["kettle|bowl[^.]{0,80}(copper|fib|shape|material)","\\b(head|membrane|calfskin|calf|plastic|mylar)\\b","copper|fiberglass|aluminium|aluminum"]),
('T2','음높이가 뚜렷하게 들리는 까닭은 무엇이라 하는가? 막의 진동 모드와 배음 비율, 공기와 케틀의 몫은?',["mode","harmonic|overtone|partial","air|kettle[^.]{0,60}(resona|frequen)","1\\.5|3:2|ratio|2:3"]),
('T2','페달은 음을 어떻게 바꾸는가? 페달의 종류, 튜닝 게이지, 다른 조율 방식(핸드 스크루, 로터리, 체인)은?',["pedal[^.]{0,80}(tension|pitch|tune|tuning|head)","gauge","(balanced|ratchet|berlin|dresden|clutch|spring|friction)","hand[- ]?(screw|tuned)|chain|rotary|T-handle"]),
('T2','연주하는 도중 조율을 바꾸는 데 얼마나 걸리고 무엇이 필요하다고 하는가? 작곡가에게 권하는 것, 귀로 확인하는 것, 한계는?',["(time|seconds|bars|measures|rests?|quick|fast)[^.]{0,80}(tun|pitch|pedal|change)","(chang|retun)\\w*[^.]{0,80}(pitch|tuning|note)","by ear|intonation|hum"]),
('T2','관현악에서는 보통 몇 대를 쓰고 어떻게 늘어놓는가? 어떤 크기인가? 지역에 따른 차이는?',["(set of|usually|typically|standard)[^.]{0,80}(two|three|four|five|drums|timpani)","arrang|layout|left to right|right to left|german|american","(32|29|26|23|20)"]),
('T2','말렛은 무엇으로 만들고 굳기나 재질에 따라 소리가 어떻게 달라지는가?',["(felt|flannel|wood|leather|cork|sponge|bamboo)","(hard|soft|medium)(er)?[^.]{0,60}(mallet|stick|beater|sound|attack|tone)","mallet|beater"]),
('T2','막의 어디를 치는가? 가운데나 가장자리를 치면 소리가 어떻게 달라지는가?',["(center|centre|middle|edge|rim)","(strik|hit|play)\\w*[^.]{0,60}(spot|inch|cm|from the|point|area|position)","beating spot|playing spot"]),
('T2','롤은 어떻게 치는가? 스네어 드럼의 롤과 무엇이 다른가? 빠르기를 정하는 것, 음높이와 크기에 따른 차이, 두 대에 걸친 롤은?',["\\broll","tremolo|trill","single[- ]stroke|double[- ]stroke|alternat"]),
('T2','소리를 멈추는 것(댐핑)은 어떻게 하는가? 천이나 추를 얹어 여리게 하는 것(코페르토, 뮤트)은?',["damp|muffl|\\bmute|coperto|coperti|dampen","(finger|hand|palm)[^.]{0,60}(head|sound|drum)","staccato|secco|let ring|laissez"]),
('T2','글리산도와 페달을 쓰는 특별한 효과는? 치지 않고 조율이 움직이는 소리는? 그 밖의 특수 주법은?',["gliss|slid","harmonic|cymbal|superball|sympathetic","effect"]),
('T2','셈여림, 악센트, 빠른 반복 타격, 여러 대를 오가는 연주, 엇갈려 치기에 관해 무엇이라 하는가? 어렵다고 하는 것은?',["(cross[- ]?(stick|hand|over)|crossing|sticking)","accent|dynamic|fortissimo|pianissimo|\\bloud","(rapid|fast|repeated)[^.]{0,60}(note|stroke|rhythm|passage)","difficult|virtuos|solo"]),
('T2','울림은 얼마나 이어지고 어떻게 줄어드는가? 치는 자리, 크기, 막에 따른 차이는?',["decay|sustain|ring|resonan|die(s)? away|long[- ]lasting","second(s)?\\b","dampen|radiat"]),
('T3','팀파니는 어떤 종류의 악기로 분류하고 무엇이라 부르는가? 관현악에서 맡는 일은 무엇이라 하는가? 게임 음악이나 영화 음악을 말하는 자료가 있는가?',["(is|are) (a|an)? ?(percussion|membranophone|drum|musical instrument)","(tonic|dominant|bass line|climax|support|trumpet|punctuat)","film|video game|game music|cinema"])]
d=copy.deepcopy({k:v for k,v in base.items() if k!='questions'})
d.update(instrument='timpani',profile_id='profile.timpani.modern_pedal',subject='현대 관현악용 페달 팀파니. 한 대의 이야기와 여러 대로 이룬 세트의 이야기를 섞지 않는다. 옛 악기, 핸드 스크루·로터리·체인 방식, 군악대 말 위의 북은 종류를 적고 섞지 않는다.',rules=R[:2]+["근거마다 about을 적는다: drum(한 대), set(세트), general(가르지 않고 팀파니를 말함), model(제조사나 모델 하나), historical(옛 악기나 다른 방식), other(다른 악기나 타악기 전체)"]+R[2:])
d['snippets'].update(before=150,after=300,per_question=8,per_group=3); d['questions']=[dict(id=f'T{i+1:02}',tier=t,ask=a,words=w) for i,(t,a,w) in enumerate(Q)]
json.dump(d,open('docs/ike/timpani/blind_questions.json','w'),ensure_ascii=False,indent=1)
pool=json.load(open('docs/ike/timpani/source_pool.json'))['given']; O=Path('build/ike_timpani')
T={s['stem']:re.sub(r'\s+',' ',(O/'txt'/f"{s['stem']}.txt").read_text().replace('\u00a0',' ')).strip() for s in pool}; GR={s['stem']:s['origin_group'] for s in pool}; TM={s['stem']:s['timpani_mentions'] for s in pool}
c=d['snippets']; out=['# 발췌 묶음','질문마다 정해 둔 낱말로 찾은 곳이다. 파일 이름이 출처다. 더 필요하면 texts/에서 Grep으로 찾는다.'];log={}
for x in d['questions']:
    P=[re.compile(w,re.I) for w in x['words']]; H=[]
    for k,t in T.items():
        for w in windows(t,P,c['before'],c['after']):
            near=TM[k]*200>len(t)/20 or re.search('timpan|kettle ?drum',t[max(0,w[0]-600):w[1]+600],re.I)  # 팀파니를 거의 말하지 않는 문서는 가까이에 이름이 있는 곳만
            if near: H.append((-w[2],k,w))
    G={}
    for s,k,w in sorted(H,key=lambda h:(h[0],-TM[h[1]],h[1],h[2][0])): G.setdefault(GR[k],[]).append((k,w))
    pick=[]
    for r in range(c['per_group']):
        for g in sorted(G,key=lambda g:-(G[g][r][1][2] if len(G[g])>r else 0)):
            if len(G[g])>r and len(pick)<c['per_question']: pick.append(G[g][r])
    out+=['',f"## {x['id']} {x['ask']}"]+[f"[{k}] …{T[k][a:min(b,a+900)]}…" for k,(a,b,_) in sorted(pick)]
    log[x['id']]=dict(found=len(H),given=len(pick),groups={g:len(v) for g,v in G.items()},given_files=sorted({k for k,_ in pick}))
s='\n'.join(out); (O/'snip.md').write_text(s); json.dump(dict(schema='ike.snippet_log.v1',files_searched=len(T),chars_given=len(s),by_question=log),open('docs/ike/timpani/blind_snippet_log.json','w'),ensure_ascii=False,indent=1)
b=O/'in'; shutil.rmtree(b,ignore_errors=True); (b/'texts').mkdir(parents=True)
for k,t in T.items(): (b/'texts'/f'{k}.txt').write_text(re.sub(r'(?<=[.!?]) ','\n',t))
shutil.copy(O/'snip.md',b/'snippets.md'); shutil.copy('docs/ike/timpani/blind_questions.json',b/'blind_questions.json')
p=open('docs/ike/prompts/blind_piano.txt').read()
i=p.index('파일 이름의 앞부분이 단체다'); j=p.index('\n',i)
p=p[:i]+'파일 이름의 앞부분이 단체다: yam(Yamaha), phil·hug(Philharmonia, 같은 단체), tor·torall(Extreme Orchestration 등), vsl(음원 제작사), eu(Euphonics), hyp(HyperPhysics), st(Stevens), wiki(백과).'+p[j:]
p=p.replace('"P01"','"T01"').replace('piano|grand|upright|both|model|other','drum|set|general|model|historical|other').replace('모두 12번까지','모두 10번까지')
Path('docs/ike/prompts/blind_timpani.txt').write_text(p); print(len(s),{k:v['given'] for k,v in log.items()})
