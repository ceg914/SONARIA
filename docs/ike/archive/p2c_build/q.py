import json,copy
base=json.load(open('docs/ike/viola/blind_questions.json'))
R=[r for r in base['rules'] if 'about을' not in r]
def w(path,inst,subject,about,Q,p):
    d={k:v for k,v in base.items() if k not in('questions',)}; d=copy.deepcopy(d)
    d.update(instrument=inst,profile_id=f'profile.{inst}.modern_acoustic',date='2026-12-24',subject=subject,rules=R[:2]+[about]+R[2:])
    d['snippets'].update(per_question=9,per_group=3,note='낱말은 영어 정규식이고 대소문자를 가리지 않는다. 본문을 읽기 전에 정했다. 한 단체에서 질문마다 세 곳까지만 뽑는다')
    d['questions']=[dict(id=f'{p}{i+1:02}',tier=t,ask=a,words=ws) for i,(t,a,ws) in enumerate(Q)]
    json.dump(d,open(path,'w'),ensure_ascii=False,indent=1); print(path,len(Q))
w('docs/ike/piano/blind_questions.json','piano','현대 표준 어쿠스틱 피아노(그랜드와 업라이트에 함께 해당하는 것). 디지털·포르테피아노·장난감·확장 건반은 그 종류를 적고 섞지 않는다.',
 "근거마다 about을 적는다: piano(종류를 밝히지 않고 피아노를 말함), grand, upright, both(둘을 다 이름으로 말함), model(제조사나 모델 하나), other(다른 악기나 디지털)",[
 ('T1','건반은 몇 개인가? 가장 낮은 음과 가장 높은 음은 무엇인가? 예외는?',["\\b88\\b","\\bA0\\b|\\bC8\\b|27\\.5","lowest (note|key)|highest (note|key)","\\brange\\b"]),
 ('T1','적은 음과 나는 음은 어떤 관계인가? 어떤 보표와 음자리표를 쓰는가?',["transpos","grand staff|great stave|two (staves|staffs)","sound(s)? (as|at) (written|pitch)|pitch written"]),
 ('T1','동시에 몇 음까지 낼 수 있는가? 무엇이 그 수를 정한다고 하는가?',["polyphon","ten (notes|fingers)","notes? (simultaneously|at (once|the same time))","number of notes"]),
 ('T2','건반을 누르면 해머가 어떻게 줄을 치는가? 해머가 풀려나는 것(이스케이프먼트)은 무엇인가?',["escapement|let[- ]?off","hammer (is|flies|strikes|hits|rebounds)","free flight|thrown","\\bjack\\b"]),
 ('T2','세게 치면 크기 말고 무엇이 달라지는가? 왜 그런가?',["(louder|loud|harder|forte)[^.]{0,80}(bright|partials|harmonic|spectr|timbre)","hammer (velocity|speed)","stiffness|harden|nonlinear","timbre|tone colou?r"]),
 ('T2','댐퍼는 언제 어떻게 소리를 멈추는가? 댐퍼가 없는 음은 어디인가?',["damper(s)? (fall|return|stop|lift|rest)","(no|without) dampers?|undamped","release(s|d)? (the|a) key","highest[^.]{0,60}damper|treble[^.]{0,60}damper"]),
 ('T2','음 하나에 줄이 몇 개인가? 음역마다 어떻게 다르고 낮은 줄은 어떻게 만드는가?',["three strings|two strings|one string|unison(s)? strings?|trichord|bichord","copper|wound|wrapped","number of strings"]),
 ('T2','조율은 어떻게 하는가? 기준음, 평균율, 스트레치 조율, 비조화성에 관해 무엇이라 하는가?',["A440|440 ?Hz|concert pitch","equal temperament","stretch","inharmonic"]),
 ('T2','친 음은 어떻게 줄어드는가? 처음과 나중의 빠르기, 음역에 따른 길이, 그 까닭은?',["decay","aftersound|after[- ]sound|prompt sound","sustain (time|is|of)|dies? (away|out)","double decay|two[- ]stage"]),
 ('T2','오른쪽 페달은 무엇을 하는가? 반 페달, 페달 갈아 밟기, 흐려지는 화음에 관해 무엇이라 하는가?',["damper pedal|sustain(ing)? pedal|right pedal","half[- ]pedal","legato pedal|syncopated|chang(e|ing) (the )?pedal","blur|mud"]),
 ('T2','페달로 댐퍼를 들었을 때 치지 않은 줄의 울림(공명)에 관해 무엇이라 하는가?',["sympathetic","resona(te|nce|ting)[^.]{0,80}(string|pedal|damper)","all (of )?the (strings|dampers)"]),
 ('T2','왼쪽 페달과 가운데 페달은 무엇을 하는가? 종류에 따라 무엇이 다른가?',["soft pedal|una corda|left pedal","sostenuto|middle pedal|center pedal","practice pedal|mute rail|muffler"]),
 ('T2','한 손이 닿는 폭은 얼마라고 하는가? 손 크기와 숙련도에 관해 무엇이라 하는가?',["(reach|stretch|span)[^.]{0,60}(octave|ninth|tenth|hand|9th|10th)","small(er)? hands?|hand (size|span)|large hands?","\\btenths?\\b|\\bninths?\\b"]),
 ('T2','화음을 두 손에 어떻게 나누고 펼치는가? 낮은 음역의 촘촘한 화음, 겹치기, 롤은?',["(left|right) hand[^.]{0,80}chord","roll(ed|ing)? (the )?chord|arpeggiat|broken chord","low (register|range|notes)[^.]{0,80}(muddy|thick|unclear|close)","voic(e|ing)[^.]{0,40}(chord|spac)|doubling"]),
 ('T2','아르페지오와 음계, 트릴, 빠른 반복음은 어떻게 치는가? 손가락, 엄지, 한계나 어려움은?',["thumb (over|under)","\\btrill","repeated notes?|repetition","arpeggio","\\bfingering"]),
 ('T2','레가토와 스타카토는 어떻게 만드는가? 손가락과 페달의 몫은?',["\\blegato","\\bstaccato","overlap","connect(ed|ing)?[^.]{0,40}(note|finger)"]),
 ('T3','피아노는 어떤 종류의 악기로 분류하는가? 그랜드와 업라이트에 공통된 부품은 무엇인가?',["percussion|chordophone|keyboard instrument|string(ed)? instrument","soundboard|sound board","cast[- ]iron|\\bplate\\b","\\bbridge\\b"]),
],'P')
w('docs/ike/grand_piano/blind_questions.json','grand_piano','현대 그랜드 피아노와 업라이트(수직형) 피아노의 차이. 디지털·하이브리드·스퀘어 피아노는 그 종류를 적고 섞지 않는다. 두 악기의 답을 answer 안에서 "그랜드:", "업라이트:"로 나누어 적는다.',
 "근거마다 about을 적는다: grand, upright, both(한 문장이 둘을 다 이름으로 말함), piano(종류를 밝히지 않음), model(제조사나 모델 하나), other. 업라이트를 vertical, console, spinet 등으로 부르는 문장은 그 이름을 note에 적는다",[
 ('T2','줄과 울림판은 각각 어떤 방향으로 놓이는가? 해머는 어느 방향으로 움직이는가?',["(vertical|upright)[^.]{0,80}(string|soundboard|hammer)","(horizontal)[^.]{0,80}(string|soundboard|hammer|grand)","hammers? (move|strike|swing)[^.]{0,60}(up|side|horizontal|forward)"]),
 ('T2','해머는 무엇의 힘으로 제자리에 돌아오는가?',["gravity","\\bsprings?\\b[^.]{0,60}(hammer|return|action|damper)","bridle|strap|back ?check|catcher"]),
 ('T2','빠른 반복 타건은 어떻게 다른가? 이중 이스케이프먼트(반복 레버)는 무엇이고 어디에 있는가? 초당 횟수를 말하는 자료는?',["repetition (lever|spring)|double escapement|double[- ]repetition","(repeat|repetition)[^.]{0,80}(fast|quick|rapid|speed|per second|times)","\\b(\\d+|seven|fourteen) times (a|per) second|per second"]),
 ('T2','건반이 얼마나 올라와야 같은 음을 다시 칠 수 있다고 하는가?',["(key|keys)[^.]{0,80}(all the way|fully|halfway|half way|partially|return)","rest position|before (the|a) (note|key)[^.]{0,40}repeat","without (fully )?releas|full(y)? releas"]),
 ('T2','왼쪽(소프트, 우나 코르다) 페달은 각각 어떻게 작동하는가? 음색은 어떻게 달라진다고 하는가?',["una corda|soft pedal","(shift|shifts|moves?)[^.]{0,60}(action|keyboard|hammers?|side|right|left)","(hammers?|rail)[^.]{0,60}(closer|nearer|toward)","two (of the three )?strings|one string"]),
 ('T2','가운데 페달은 각각 무엇을 하는가? 소스테누토가 있는 것과 없는 것은? 두 페달 악기는?',["sostenuto|middle pedal|center pedal","practice pedal|muffler|mute|celeste","bass sustain|bass[^.]{0,40}dampers?","two pedals|three pedals|third pedal"]),
 ('T2','오른쪽(댐퍼) 페달의 작동이나 댐퍼의 위치는 어떻게 다른가?',["dampers?[^.]{0,80}(above|below|under|top of|gravity|spring|in front)","damper pedal|sustain pedal","overdamp|birdcage|damper (head|felt|lever)"]),
 ('T2','터치(건반의 무게와 길이, 조절)는 어떻게 다르다고 하는가?',["touch[ -]?weight|down ?weight|key ?weight|heavier|lighter","\\btouch\\b[^.]{0,80}(grand|upright|vertical)","key(s)? (length|are longer|longer|shorter)|longer keys","control|responsive|sensitiv"]),
 ('T2','크기(높이, 길이)와 줄의 길이는 각각 어떠한가? 소리에 주는 영향은?',["\\b(inches|feet|cm|centimet\\w+|metres|meters|\\d+'\\d*)\\b[^.]{0,80}(grand|upright|vertical|console|spinet|studio)","(longer|shorter|length)[^.]{0,60}strings?|strings?[^.]{0,60}(longer|shorter)","spinet|console|studio"]),
 ('T2','음색, 셈여림의 폭, 울림은 어떻게 다르다고 하는가? 조건이나 예외는?',["(grand|upright|vertical)[^.]{0,100}(tone|sound|dynamic|volume|resonan|sustain)","dynamic range","(large|tall|better|good)[^.]{0,40}(upright|vertical)[^.]{0,80}(grand)"]),
 ('T2','소리가 나오는 방향과 놓는 자리, 뚜껑은 어떻게 다른가?',["\\blid\\b","(against|near|away from)[^.]{0,30}wall","project|direction|radiat"]),
 ('T2','연주자에게 어떤 악기를 어떤 때 권하는가? 수준과 쓰임에 관해 무엇이라 하는가?',["(advanced|classical|professional|beginner|concert|jazz|popular)[^.]{0,80}(grand|upright|vertical)","(grand|upright|vertical)[^.]{0,80}(advanced|classical|professional|beginner|concert|jazz|practice)"]),
 ('T3','액션의 부품은 무엇이고 두 악기에서 이름이나 구조가 어떻게 다른가? 스피넷의 드롭 액션은?',["wippen|whippen|repetition","\\bjack\\b|sticker|capstan","drop action|indirect","action (of|in|is|parts|differ)"]),
 ('T3','그랜드와 업라이트를 각각 어떻게 정의하고 부르는가?',["(grand|upright|vertical) pianos? (is|are|has|have)","also (called|known)","baby grand|concert grand|parlou?r"]),
],'D')
