"""P2-F.2 재검토 묶음. DBS-R-03을 고치고, 원문의 표제와 앞뒤 줄을 그대로 싣는다."""
import json,re,sys,shutil
sys.path.insert(0,'docs/ike/tools')
from pathlib import Path
CA=Path('build/ike_cache/txt');OUT=Path('build/ike_sessions/p2f2_in2');shutil.rmtree(OUT,ignore_errors=True);OUT.mkdir(parents=True)
P=Path('docs/ike/double_bass/composition_rules.json');raw=P.read_text();R=json.loads(raw);r=[r for r in R['rules'] if r['id']=='DBS-R-03'][0]
new=dict(ai_action='낮은음자리표의 관현악 파트는 악보로 내보낼 때 12반음을 더해 적는다. 테너·높은음자리표를 쓰면 한 옥타브 낮게 나는 기보인지 묻고, 답에 맞춰 적은 뒤 악보에 밝힌다',note='데이터의 음은 나는 음이다. MIDI로 낼 때는 옮기지 않는다. 테너·높은음자리표에서 옥타브를 밝히라는 말은 TOR의 것이다.')
if r['ai_action']!=new['ai_action']:
  r['history'].append(dict(date='2026-12-26',stage='P2-F.2',reason='P2-F.2 검토: 12반음을 더하는 조건(낮은음자리표의 관현악 파트)이 ai_action에 없었다. 덧붙임의 빠진 마침표도 넣음',previous={k:r[k] for k in new}));r.update(new)
  ind=len(re.match(r'\{\n( *)',raw).group(1));P.write_text(json.dumps(R,ensure_ascii=False,indent=ind)+('\n' if raw.endswith('\n') else ''))
def ctx(stem,ex,b=9,a=6):
  L=(CA/f'{stem}.txt').read_text(errors='replace').split('\n');off=[];w=[]
  for n,l in enumerate(L):
    for t in re.findall(r'\w+',l): w.append(t.lower());off.append(n)
  e=[t.lower() for t in re.findall(r'\w+',ex)]
  for i in range(len(w)):
    if w[i:i+len(e)]==e: return ' ⏎ '.join(x.strip()[:420] for x in L[max(0,off[i]-b):off[i+len(e)-1]+a+1] if x.strip())
  raise SystemExit(f'못 찾음 {stem} {ex}')
def ev(e,S,b,a):
  s=S[e['source_id']];return f"- 단체 {s['origin_group']} | {s['title']} | {s['url']}\n  인용: \"{e['excerpt']}\"\n  원문 줄: {ctx(s['cache_stem'],e['excerpt'],b,a)}\n"
d=json.load(open('docs/ike/double_bass/research.json'));C={c['id']:c for c in d['claims']};S={s['source_id']:s for s in d['sources']}
x='원문 줄은 웹 본문을 그대로 옮긴 것이고 ⏎는 줄바꿈이다. 표제와 설명이 다른 줄에 있다.\n\n# A. 작곡 규칙\n기본 대상: 표준 조율, 익스텐션 없는 관현악 4현 더블베이스. 데이터의 음은 나는 음(MIDI, 60=C4)이다. conditional은 조건을 보이고 경고하는 수준이다. 실제 악기의 이야기이고 음원의 능력은 말하지 않는다.\n'
x+=f"## DBS-R-03 ({r['topic']}) {r['enforcement']}, 독주와 합주 둘 다\n규칙: {r['rule']}\nAI가 할 일: {r['ai_action']}\n덧붙임: {r['note']}\n근거: {', '.join(r['claims'])}\n\n"
for i in r['claims']:
  c=C[i];x+=f"### {i} {c['verdict']} | {c['statement']}\n조건: {c['conditions']}\n"+''.join(ev(e,S,1,1) for e in c['evidence'])
x+='''
# B. 악기 주장 셋
승인 기준: 비백과 단체 2곳 이상이 문장 전체를 직접 말해야 한다. 같은 단체의 두 페이지는 한 곳이다. 악기군 전체를 말하는 출처는 이 악기를 포함하고 이 악기의 예외가 없을 때 센다.
TOR의 string-basics: "The bowed string family of the modern symphony orchestra consists of only four instruments: violin, viola, cello, and bass."
'''
a={c['id']:c['suggested'] for c in json.load(open('docs/ike/p2f1/rules_answer.json'))['claims']}
L='Slurred passages without any additional articulations are played as smoothly as possible.'
T='Fingered tremolos quickly oscillate between two pitches, resembling trills. While trills are always a half- or whole-step apart, fingered tremolos may alternate between larger intervals.'
for ins,i,src,ex in(('violin','VLN-I-051','SRC-TOR-ALTERNATIVE-TIMBRES',T),('viola','VLA-I-033','SRC-TOR-RIGHT-HAND-TECHNIQUES',L),('cello','VCL-I-039','SRC-TOR-RIGHT-HAND-TECHNIQUES',L)):
  d2=json.load(open(f'docs/ike/{ins}/research.json'));S2={s['source_id']:s for s in d2['sources']};c=[c for c in d2['claims'] if c['id']==i][0]
  x+=f"### {i} | {a[i]}\n대상: {c['scope']}\n"+''.join(ev(e,S2,9,6) for e in [e for e in c['evidence'] if 'HUG' in e['source_id']])+ev(dict(source_id=src,excerpt=ex),S2,3,2)
(OUT/'packet.md').write_text(x);print(len(x))
