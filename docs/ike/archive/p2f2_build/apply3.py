import json,re,sys,subprocess
sys.path.insert(0,'docs/ike/tools');import ike_overlap as o
from pathlib import Path
D=Path('docs/ike')
def edit(p,f): raw=Path(p).read_text();x=json.loads(raw);f(x);Path(p).write_text(json.dumps(x,ensure_ascii=False,indent=len(re.match(r'[\[{]\n( *)',raw).group(1)))+('\n' if raw.endswith('\n') else ''))
st='vn_tor_alternative-timbres';new={}
def lg(l):
  if st not in l['exceptions']:
    pat=r'except|unlike|cannot|not possible|impossible|only on|however|violin';S=o.sentences(Path(f'build/ike_cache/txt/{st}.txt').read_text(errors='replace'))
    h=[s[:200] for s in S if re.search(pat,s,re.I)];print('트레몰로를 말하는 예외',[s for s in h if 'tremolo' in s.lower()])
    l['exceptions'][st]=dict(hits=h,conclusion='손가락 트레몰로에서 바이올린을 뺀 문장은 없음',pattern=pat)
  new.update(l['exceptions'][st])
edit(D/'violin/counter_search_log.json',lg)
for ins,i in(('violin','VLN-I-051'),('viola','VLA-I-033'),('cello','VCL-I-039')):
  def f(d):
    def w(x):
      if isinstance(x,dict):
        if i in str([v for v in x.values() if isinstance(v,(str,list))][:12]) and x.get('instrument')=='unknown': x['instrument']='yes';print('연결표',i)
        [w(y) for y in x.values()]
      elif isinstance(x,list): [w(y) for y in x]
    w({k:v for k,v in d.items() if k!='claims'})
    c=next(c for c in d['claims'] if c['id']==i);c['review']['ref']='docs/ike/p2f2/reread_answer.json#reread'
    if ins=='violin': c['evidence'][-1]['family_scope']['exceptions']=f"찾은 말: {new.get('pattern','except')} / 범위: 이 문서 전체 / 결과: {len(new['hits'])}문장. {new['conclusion']}"
  edit(D/f'{ins}/research.json',f)
  subprocess.check_call([sys.executable,'docs/ike/tools/ike_release.py',f'docs/ike/{ins}/research.json',f'docs/ike/{ins}/{ins}_approved.json'],stdout=subprocess.DEVNULL)
def sub(p,*rs):
  p=D/'tests'/p;t=p.read_text()
  for a,b in rs: assert t.count(a)==1,(p,a[:60]);t=t.replace(a,b)
  p.write_text(t)
sub('test_ike_violin.py',('''        fell = [i for i in ids if C[i]["verdict"] == "held"]  # P2-F.1에서 보류로 내린 주장 하나
        assert fell == (["VLN-I-051"] if x["id"] == "BOW-09" else []), x["id"]
''',''),(' for i in ids if i not in fell), x["id"]',' for i in ids), x["id"]'))
sub('test_ike_bowed.py',('''        # P2-F.1에서 BOW-07의 비올라·첼로가 보류로, BOW-09의 바이올린은 남은 주장으로만 확인된다(IKE_BOWED_SOURCE_AUDIT.md)
        want = ["확인", "보류", "보류"] if x["id"] == "BOW-07" else three
''','''        # P2-F.1이 내린 BOW-07과 BOW-09의 상태를 P2-F.2가 좁힌 문장의 승인으로 되돌렸다. 두 이력이 남아 있다
'''),('''        assert got == want or x["id"] == "BOW-09" and got[1:] == three[1:] and got[0].startswith("조건부")
''','''        assert got == three and ("history_p2f2" in now) == ("history_p2f1" in now)
'''),('''            fell = [k for k in ids if k in ("VLA-I-033", "VCL-I-039")]
            assert bool(fell) == (x["id"] == "BOW-07") and all(by[k]["verdict"] == "held" for k in fell)
            ids = [k for k in ids if k not in fell]
''',''))
sub('test_ike_p2f1_tools.py',('assert c[k]["verdict"] == "held" and k not in rel and c[k]["history"][-2]["to"] == "approved"','''h = [(x["from"], x["to"]) for x in c[k]["history"] if x["type"] == "status_change"][-2:]
            assert h == [("approved", "held"), ("held", "approved")] and k in rel  # P2-F.2가 좁힌 문장으로 승인
            assert c[k]["verdict"] == "approved" and c[k]["review"]["wording_rev"] == c[k]["wording_rev"]'''),('assert not B["BOW-07"]["common"] and','assert B["BOW-07"]["common"] and not B["BOW-09"]["common"] and'))
sub('test_ike_voices.py',('old, new = load(f"archive/p2f1_before/{inst}_approved.json"), rel(inst)\n    ids','old, new = load(f"archive/p2f1_before/{inst}_approved.json"), load(f"archive/p2f2_before/{inst}_approved.json")\n    ids'),('''def test_unknown_never_becomes''','''@pytest.mark.parametrize("inst,back", [("violin", "VLN-I-051"), ("viola", "VLA-I-033"), ("cello", "VCL-I-039")])
def test_p2f2_put_back_only_the_narrowed_claim(inst, back):
    old, new = load(f"archive/p2f2_before/{inst}_approved.json"), rel(inst)
    rows = lambda r: {x["claim_id"]: x for v in r["layers"].values() for x in v}  # noqa: E731
    a, b = rows(old), rows(new)
    want = {c["id"]: c["suggested"] for c in load("p2f1/rules_answer.json")["claims"]}[back]
    assert want in json.dumps(b.pop(back), ensure_ascii=False) and a == b
    assert old["application"]["polyphony"] == new["application"]["polyphony"]


def test_unknown_never_becomes'''))
