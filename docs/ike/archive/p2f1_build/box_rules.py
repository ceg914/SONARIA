import json,sys,shutil
sys.path.insert(0,'docs/ike/tools');import ike_overlap as o
from pathlib import Path
CA=Path('build/ike_cache/txt');OUT=Path('build/ike_sessions/p2f1_rules_in');shutil.rmtree(OUT,ignore_errors=True);OUT.mkdir(parents=True)
B='docs/ike/double_bass/';R=json.load(open(B+'composition_rules.json'));d=json.load(open(B+'research.json'));C={c['id']:c for c in d['claims']};S={s['source_id']:s for s in d['sources']}
six=['DBS-R-02','DBS-R-05','DBS-R-13','DBS-R-16','DBS-R-18','DBP-R-03']
def ctx(stem,ex):
  t=o.sentences((CA/f'{stem}.txt').read_text(errors='replace'));a,b=o.locate(t,ex)
  return ' '.join(t[max(0,a-2):b+3])[:900] if a>=0 else '(앞뒤를 찾지 못함)'
def show(c,S):
  s=f"### {c['id']} 판정 {c['verdict']} | {c['statement']}\n대상: {c['scope']} | 조건: {c['conditions']} | 값: {json.dumps(c.get('approved_value'),ensure_ascii=False)}\n"
  for e in c['evidence']:
    s+=f"- {S[e['source_id']]['title'][:80]} [{S[e['source_id']]['origin_group']}] ({e['supports']}): \"{e['excerpt']}\"\n  앞뒤: {ctx(S[e['source_id']]['cache_stem'],e['excerpt'])}\n"
  return s
x='# A. 작곡 규칙 여섯\n기본 대상: 표준 조율, 익스텐션 없는 관현악 4현 더블베이스. 음은 나는 음(MIDI, 60=C4)이다. 적는 음은 12반음 높다.\n강제 수준: hard 어기면 고침, conditional 조건을 보이고 경고, advisory 제안만.\n\n'
allr={r['id']:r for r in R['rules']+R['patch_rules']['rules']};need=[]
for i in six:
  r=allr[i];x+=f"## {i} ({r['topic']}) {r['enforcement']}\n규칙: {r['rule']}\nAI가 할 일: {r['ai_action']}\n덧붙임: {r.get('note','')}\n근거: {r['claims']} | 편성: {r['setting']}\n\n";need+=[c for c in r['claims'] if c in C and c not in need]
x+='# 근거 주장\n'+'\n'.join(show(C[i],S) for i in need)
x+='\n# 보류된 주장(규칙이 기대면 안 되는 것)\n'+'\n'.join(f"{i}: {C[i]['statement']} ({C[i]['hold_reason']})" for i in('DBS-I-017','DBS-I-018','DBS-I-019','DBS-I-022','DBS-I-025','DBS-I-027','DBS-I-074','DBS-I-076'))
pc={c['id']:c for c in json.load(open(B+'patch/patch_claims.json'))['claims']}
x+='\n\n# 음원 주장\n'+'\n'.join(f"{i}: {pc[i]['statement']} | 한계: {pc[i]['limits']}" for i in('DBS-E-003','DBS-P-003'))
p=json.load(open(B+'patch/vsco_ks.json'));m={a:{n:v.get('max_sustain_s') for n,v in p['render_checks']['PE-07']['by_keyswitch'][a]['keys'].items()} for a in('84','85','88','86','87') if a in p['render_checks']['PE-07']['by_keyswitch']}
x+='\n측정값(가장 큰 때보다 40 dB 작아지는 때, 초. 키스위치별 건반별): '+json.dumps(m)+' 이름: '+json.dumps([a['label'] for a in p['articulations']],ensure_ascii=False)
x+='\n\n# B. 근거를 바꾼 주장 셋\nStevens의 문장이 Hugill의 문장과 겹쳐 독립 근거로 세지 않기로 했다. 대신 TOR의 문장을 더하려 한다. 문장은 그대로다. Hugill은 이 악기의 페이지다. TOR은 활현악기 전체를 말하며 "The bowed string family of the modern symphony orchestra consists of only four instruments: violin, viola, cello, and bass."라고 적는다.\n'
for ins,i,src,ex in(('violin','VLN-I-051','SRC-TOR-ALTERNATIVE-TIMBRES','Fingered tremolos quickly oscillate between two pitches, resembling trills. While trills are always a half- or whole-step apart, fingered tremolos may alternate between larger intervals.'),('viola','VLA-I-033','SRC-TOR-RIGHT-HAND-TECHNIQUES','Slurred passages without any additional articulations are played as smoothly as possible.'),('cello','VCL-I-039','SRC-TOR-RIGHT-HAND-TECHNIQUES','Slurred passages without any additional articulations are played as smoothly as possible.')):
  d2=json.load(open(f'docs/ike/{ins}/research.json'));S2={s['source_id']:s for s in d2['sources']};c=[c for c in d2['claims'] if c['id']==i][0]
  ev=[e for e in c['evidence'] if 'HUG' in e['source_id']]+[dict(source_id=src,supports='yes',excerpt=ex)]
  x+=show(dict(c,evidence=ev,verdict='검토 중'),S2)
(OUT/'packet.md').write_text(x);print(len(x))
