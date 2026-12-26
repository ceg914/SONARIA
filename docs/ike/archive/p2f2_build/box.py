"""P2-F.2 검토 묶음. 앞 검토의 결론, 고친 까닭, 기대하는 답은 넣지 않는다."""
import json,sys,shutil
sys.path.insert(0,'docs/ike/tools');import ike_overlap as o
from pathlib import Path
CA=Path('build/ike_cache/txt');OUT=Path('build/ike_sessions/p2f2_in');shutil.rmtree(OUT,ignore_errors=True);OUT.mkdir(parents=True)
B='docs/ike/double_bass/';R=json.load(open(B+'composition_rules.json'));d=json.load(open(B+'research.json'));C={c['id']:c for c in d['claims']};S={s['source_id']:s for s in d['sources']}
six=['DBS-R-02','DBS-R-03','DBS-R-06','DBS-R-08','DBS-R-11','DBS-R-13'];bad=[]
def ctx(stem,ex,n=1):
  t=o.sentences((CA/f'{stem}.txt').read_text(errors='replace'));a,b=o.locate(t,ex)
  if a<0: bad.append((stem,ex));return '(찾지 못함)'
  return ' '.join(t[max(0,a-n):b+n+1])[:300]
def ev(e,S):
  s=S[e['source_id']];c=ctx(s['cache_stem'],e['excerpt']);return f"- {s['origin_group']} ({s['cache_stem']}): "+(f'"{e["excerpt"]}"' if len(c)-len(e['excerpt'])<25 or s['origin_group'].startswith('wiki') else f'"{e["excerpt"]}" / 앞뒤: {c}')+'\n'
x='# A. 작곡 규칙 여섯\n기본 대상: 표준 조율(E-A-D-G), 익스텐션 없는 관현악 4현 더블베이스. 음은 나는 음(MIDI, 60=C4), 적는 음은 12반음 높다. 가장 낮은 개방현은 28(E1).\n강제 수준: hard 어기면 고침, conditional 조건을 보이고 경고, advisory 제안만. 편성: solo 한 연주자, section 합주, both 둘 다. 규칙은 모두 실제 악기의 이야기이고 음원이 그 음을 내는지는 말하지 않는다.\n\n'
allr={r['id']:r for r in R['rules']};need=[]
for i in six:
  r=allr[i];x+=f"## {i} ({r['topic']}) {r['enforcement']}, {r['setting']}\n규칙: {r['rule']}\nAI가 할 일: {r['ai_action']}\n덧붙임: {r.get('note') or '없음'}\n근거: {', '.join(r['claims'])}\n\n";need+=[c for c in r['claims'] if c not in need]
x+='# 근거 주장\n출처 표시는 단체(페이지)다.\n'
for i in need:
  c=C[i];x+=f"### {i} {c['verdict']} | {c['statement']}\n조건: {c['conditions']} | 값: {json.dumps(c.get('approved_value'),ensure_ascii=False)}\n"+''.join(ev(e,S) for e in c['evidence'])
x+='\n# 보류된 주장(규칙이 기대면 안 되는 것)\n'+'\n'.join(f"{i}: {C[i]['statement']}" for i in('DBS-I-017','DBS-I-018','DBS-I-019','DBS-I-074','DBS-I-076'))
x+='''

# B. 악기 주장 셋
승인 기준: 비백과 단체 2곳 이상이 문장 전체를 직접 말해야 한다. 같은 단체의 두 페이지는 한 곳이다. 악기군 전체를 말하는 출처는 이 악기를 포함하고 이 악기의 예외가 없을 때 센다.
TOR의 string-basics는 이렇게 적는다: "The bowed string family of the modern symphony orchestra consists of only four instruments: violin, viola, cello, and bass."
'''
a={c['id']:c['suggested'] for c in json.load(open('docs/ike/p2f1/rules_answer.json'))['claims']}
L='Slurred passages without any additional articulations are played as smoothly as possible.'
T='Fingered tremolos quickly oscillate between two pitches, resembling trills. While trills are always a half- or whole-step apart, fingered tremolos may alternate between larger intervals.'
for ins,i,src,ex in(('violin','VLN-I-051','SRC-TOR-ALTERNATIVE-TIMBRES',T),('viola','VLA-I-033','SRC-TOR-RIGHT-HAND-TECHNIQUES',L),('cello','VCL-I-039','SRC-TOR-RIGHT-HAND-TECHNIQUES',L)):
  d2=json.load(open(f'docs/ike/{ins}/research.json'));S2={s['source_id']:s for s in d2['sources']};c=[c for c in d2['claims'] if c['id']==i][0]
  x+=f"### {i} | {a[i]}\n대상: {c['scope']}\n"+''.join(ev(e,S2) for e in [e for e in c['evidence'] if 'HUG' in e['source_id']]+[dict(source_id=src,excerpt=ex)])
(OUT/'packet.md').write_text(x);print(len(x),'못 찾음',bad)
