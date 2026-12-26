import json,re,shutil,sys
from pathlib import Path
sys.path.insert(0,'docs/ike/tools'); from ike_snippets import windows
base=json.load(open('docs/ike/cello/blind_questions.json')); BR=[r.replace('cello(첼로를 이름으로 말함)','bass(더블베이스를 이름으로 말하고 종류를 밝히지 않음), ext(저음 C 익스텐션), five(5현), solo(독주 조율), jazz(재즈·대중음악의 더블베이스)').replace('첼로 문서','더블베이스 문서') for r in base['rules']]
Q=[('T1','개방현은 몇 개이고 각각 어떤 음인가? 적는 음인지 나는 음인지, 현 사이의 음정은 무엇이라 하는가?',['\\btun(ed|ing)\\b','open strings?','E,? ?A,? ?D,? ?(and )?G|\\bE1\\b|\\bG2\\b','fourths|fifths']),
('T1','악보에 적힌 음과 나는 음은 어떤 관계인가? 음자리표는 무엇을 언제 쓰는가? 하모닉스나 독주곡에서 달라진다고 하는가?',['transpos','octave (lower|below|higher)','(tenor|treble|bass|alto) clef|\\bclefs?\\b','sound(s|ing)?\\b[^.]{0,50}(written|notated)|written[^.]{0,50}sound']),
('T1','가장 낮은 음은 무엇인가? 표준 악기, 익스텐션, 5현에서 각각 어떻게 다르다고 하는가?',['lowest (note|pitch|string)','extension|extend(ed)? ','five[- ]string|5[- ]string|fifth string','low (C|B|E)\\b']),
('T1','가장 높은 음은 무엇인가? 관현악에서 권하는 범위, 독주자의 범위, 물리적으로 가능한 범위를 자료가 나누면 나누어 적는다.',['highest (note|pitch)','\\brange\\b','\\b[A-G][♭♯#b]?[3-6]\\b','upper (limit|register|range)|solo(ist)?s?\\b[^.]{0,60}(high|range)']),
('T1','활로 그을 때 한 번에 몇 음을 낼 수 있는가? 둘, 셋, 넷을 어떻게 구별하고 어떤 단서를 다는가?',['(double|triple|quadruple|multiple)[ -]stop','(three|four|two) (strings|notes) (at once|simultaneous|at the same time)','\\bchords?\\b']),
('T2','겹음은 어떤 음정이 쉽고 어려우며, 할 수 없다고 하는 조합은? 개방현이 끼면 무엇이 달라지는가? 피치카토에서는 다른가?',['double[ -]stop','adjacent strings?|same string','(sixths|thirds|octaves|tenths|fifths|fourths)\\b','impossible|not possible|avoid']),
('T2','한 포지션에서 손가락은 어떤 음정을 덮는가? 어느 손가락을 쓰고, 첼로나 바이올린과 무엇이 다르다고 하는가?',['\\bhand (span|position|frame)|\\bspan','\\bstretch|extension','(first|1st|third|3rd|fourth|4th|index|little|ring) finger','whole[- ]step|half[- ]step|semitone|whole tone|spacing','Simandl|Rabbath|fingering']),
('T2','포지션을 옮기는 것과 큰 도약에 관해 무엇이라 하는가? 엄지 포지션은 언제 어떻게 쓰는가?',['positions?\\b','\\bshift(ing|s|ed)?\\b','\\bleaps?\\b|jump','thumb']),
('T2','현마다, 음역마다 음색과 반응이 어떠하다고 하는가? 낮은 음과 높은 음의 또렷함, 크기, 울림은?',['(E|A|D|G)[- ]string','\\b(bright|dark|rich|nasal|thin|muddy|heavy|deep|resonan\\w+|clear|powerful)\\b','low(er|est)? (register|range|notes)|high(er)? (register|range|notes)','project|audib|respon']),
('T2','현을 옮기거나 건너뛰는 것, 개방현의 소리와 쓰임에 관해 무엇이라 하는가?',['string cross|cross(ing)? strings|change of string','skip(ping)? (a |over )?string|non-?adjacent','open strings?']),
('T2','프렌치 보우와 저먼 보우는 무엇이 다른가? 활의 길이와 무게, 한 활에 담을 수 있는 시간은 다른 현악기와 어떻게 다르다고 하는가?',['French|German','underhand|overhand','bows?\\b[^.]{0,60}(short|heav|long|weigh)','bow (length|change|speed|pressure)|seconds']),
('T2','올림활과 내림활은 무엇이 다르고 언제 쓰는가? 방향의 이름은 바이올린과 다른가?',['\\b(up|down)[- ]?bow','strong beat|weak beat|downbeat|upbeat|accent']),
('T2','아르코, 레가토, 데타셰, 마르텔레, 스타카토, 스피카토는 이 악기에서 어떻게 연주하고 어떤 단서를 다는가?',['\\bslur|legato','d[ée]tach[ée]','martel','staccato','spiccato|off[- ]the[- ]string|ricochet|saltato|bounc']),
('T2','피치카토는 어떻게 하고 울림은 어떠하다고 하는가? 스냅, 왼손, 두 손가락, 화음 피치카토, 빠르기, 아르코와 바꾸는 데 관해서는?',['pizz','\\barco\\b','snap|Bart[oó]k|slap','pluck','ring|sustain|decay|reson']),
('T2','재즈와 대중음악에서는 어떻게 연주한다고 하는가? 관현악과 무엇이 다른가? 워킹 베이스, 슬랩, 줄의 높이와 종류, 앰프는?',['jazz|bluegrass|rockabilly|blues','walking','slap','amplif|pickup|action\\b|steel strings|gut']),
('T2','트레몰로에는 어떤 종류가 있고 어떻게 하는가? 손가락 트레몰로와 트릴의 음정 제약은?',['tremol','finger(ed)? trem|bowed trem','\\btrill']),
('T2','자연 하모닉스와 인공 하모닉스는 어떻게 내고 어떤 음이 나는가? 어디까지 쓰며, 할 수 없거나 믿을 수 없다고 하는 것은?',['harmonic','\\bnode|lightly','artificial','two octaves','overtone|partial']),
('T2','글리산도와 포르타멘토는 어떻게 하고 어떤 제약이 있는가?',['gliss','portament','\\bslid(e|ing)']),
('T2','비브라토는 어떻게 만들고 빠르기와 폭은 어떠하다고 하는가? 개방현에서는?',['vibrato','non[- ]?vib|senza vib']),
('T2','약음기를 달고 떼는 데 관해 무엇이라 하는가? 소리는 어떻게 달라지는가? 술 폰티첼로, 술 타스토, 콜 레뇨는?',['\\bmut(e|es|ed|ing)\\b|sordin','time[^.]{0,60}mute|mute[^.]{0,80}(time|seconds|bars|beats)','ponticello','tasto','col legno']),
('T2','빠른 악구, 민첩함, 체력, 셈여림에 관해 무엇이라 하는가? 어떤 악구가 어렵거나 피해야 한다고 하는가?',['\\b(agil|difficult|challeng|awkward|tir|fatigue|virtuos|idiomatic)\\w*','fast|rapid|quick|speed','\\b(loud|soft|dynamic|forte|piano)\\b']),
('T2','관현악과 실내악에서 어떤 역할을 하고 몇 명이 맡는가? 첼로와 옥타브로 겹치는 것, divisi, 독주는?',['divisi|div\\.','\\bsection\\b','\\bsolo','cellos?\\b[^.]{0,80}(octave|doubl)|doubl\\w*[^.]{0,80}cello','(\\w+) (double )?basses\\b']),
('T1','독주 조율과 그 밖의 조율은 무엇이고 적는 음과 나는 음은 어떻게 달라지는가? 5도 조율, 스코르다투라는?',['solo tuning|orchestra(l)? tuning','F#|F♯|F-sharp','scordatura|detun|fifths tuning|tuned in fifths|tuned up','whole tone|whole step']),
('T3','몸통과 줄의 길이, 재료, 크기의 종류, 몸통 모양은 어떠한가? 어떻게 분류하고 무엇이라 부르는가? 서서 연주하는가 앉아서 연주하는가?',['\\b(cm|mm|inches|feet|metres|meters)\\b','3/4|4/4|three[- ]quarter|full[- ]size','famil(y|ies)|viol\\b|gamba','stool|stand(ing)?\\b|endpin|shoulders?','called|known as|also'])]
d=dict(schema='ike.blind_questions.v3',instrument='double_bass',profile_id='profile.double_bass.orchestral_4_string',date='2026-12-26',criteria_version='v4',subject='표준 관현악 4현 더블베이스(표준 조율, 익스텐션 없음). 익스텐션, 5현, 독주 조율, 재즈의 이야기는 종류를 적고 섞지 않는다. 일렉트릭 베이스, 첼로, 바이올린 이야기는 답이 아니다.',rules=BR+['근거마다 about을 적는다. 음높이를 옮길 때 자료가 적는 음(written)을 말하는지 나는 음(sounding)을 말하는지 basis에 적는다. 자료가 밝히지 않으면 unknown'],
 snippets=dict(before=140,after=280,per_question=8,per_group=3,note='낱말은 영어 정규식이고 대소문자를 가리지 않는다. 본문을 읽기 전에 정했다'),questions=[dict(id=f'D{n+1:02}',tier=t,ask=a,words=w) for n,(t,a,w) in enumerate(Q)])
json.dump(d,open('docs/ike/double_bass/blind_questions.json','w'),ensure_ascii=False,indent=1)
pool=json.load(open('docs/ike/double_bass/source_pool.json'))['given']; O=Path('build/ike_bass'); GR={s['stem']:s['origin_group'] for s in pool}
T={s['stem']:re.sub(r'\s+',' ',(O/'txt'/f"{s['stem']}.txt").read_text().replace('\u00a0',' ')).strip() for s in pool}
rx=r'\bbass(es)?\b|contrabass(?!oon)'; own=lambda k:bool(re.match('tor_bass|tor_all|tor_blog|torres|phil_|hug_bas|hugm_|hyp_bass|wiki_Double_bass|wiki_Walking',k)); c=d['snippets']; log={}
out=['# 발췌 묶음','질문마다 정해 둔 낱말로 찾은 곳이다. 파일 이름이 출처다. 더 필요하면 texts/에서 Grep으로 찾는다.']
for x in d['questions']:
    P=[re.compile(w,re.I) for w in x['words']]; H=[]
    for k,t in T.items():
        for w in windows(t,P,c['before'],c['after']):
            near=re.search(rx,t[max(0,w[0]-250):w[1]+250],re.I)
            if own(k) or near: H.append((-w[2]-(1.5 if own(k) else 0),k,w))
    G={}
    for s,k,w in sorted(H,key=lambda h:(h[0],h[1],h[2][0])): G.setdefault(GR[k],[]).append((k,w))
    pick=[]
    for r in range(c['per_group']):
        for g in sorted(G,key=lambda g:(g=='wikipedia',-(G[g][r][1][2] if len(G[g])>r else 0),g)):
            if len(G[g])>r and len(pick)<c['per_question']: pick.append(G[g][r])
    out+=['',f"## {x['id']} {x['ask']}"]+[f"[{k}] …{T[k][a:min(b,a+620)]}…" for k,(a,b,_) in sorted(pick)]
    log[x['id']]=dict(found=len(H),given=len(pick),groups={g:len(v) for g,v in G.items()},given_files=sorted({k for k,_ in pick}))
s='\n'.join(out); json.dump(dict(schema='ike.snippet_log.v1',files_searched=len(T),chars_given=len(s),by_question=log),open('docs/ike/double_bass/blind_snippet_log.json','w'),ensure_ascii=False,indent=1)
b=O/'in_blind'; shutil.rmtree(b,ignore_errors=True); (b/'texts').mkdir(parents=True)
for k,t in T.items(): (b/'texts'/f'{k}.txt').write_text(re.sub(r'(?<=[.!?]) ','\n',t))
(b/'snippets.md').write_text(s); shutil.copy('docs/ike/double_bass/blind_questions.json',b)
p=open('docs/ike/prompts/blind_timpani.txt').read(); a=p.index('파일 이름의 앞부분이 단체다'); e=p.index('\n',a)
p=p[:a]+'파일 이름의 앞부분이 단체다: tor·torres(Extreme Orchestration과 Timbre and Orchestration Resource, 같은 단체), phil·hug·hugm(Philharmonia, 같은 단체), st(Stevens), mymt(My Music Theory), unsw, hyp(HyperPhysics), wiki(백과).'+p[e:]
p=p.replace('"T01"','"D01"').replace('drum|set|general|model|historical|other','bass|ext|five|solo|jazz|family|other').replace('"note": ""','"basis": "written|sounding|unknown|", "note": ""')
Path('docs/ike/prompts/blind_double_bass.txt').write_text(p); print(len(T),len(s),{k:v['given'] for k,v in log.items()}); print('bass|ext' in p,'D01' in p)
