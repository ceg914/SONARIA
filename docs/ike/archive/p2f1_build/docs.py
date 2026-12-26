import json,re
from pathlib import Path
I=Path('docs/ike');L=lambda p:json.loads((I/p).read_text())
a=L('p2f1/bowed_source_audit.json')
o=["# 현악기 출처 중복 감사 (P2-F.1, TD-74)","",
"2026-12-26. Stevens Institute(또는 같은 페이지)와 Hugill·Philharmonia 등을 따로 센 주장 34개를 다시 봤다. 원자료는 [bowed_source_audit.json](p2f1/bowed_source_audit.json), 겹침 측정은 `tools/ike_overlap.py`다.","",
"## 결과","",
"- 독립 26, 종속 가능성 4, 판단 불가 3, 동일 자료 재인용 1. 종속 가능성, 판단 불가, 재인용은 프로토콜 원천 그룹 규칙 2와 5에 따라 한 그룹으로 셌다.",
"- 등급 기준에 못 미치게 된 것은 3개다: VLN-I-051(손가락 트레몰로), VLA-I-033과 VCL-I-039(레가토). 승인에서 보류로 내렸다.",
"- 출처 수만 줄고 판정이 남은 것은 5개다: VLN-I-035, 039, 050, 059, DBS-I-044.",
"- Stevens의 문장 일부는 위키백과의 Violin technique와도 같다(11낱말, 14낱말). 어느 쪽이 먼저인지는 모른다.",
"- VLN-I-035는 Stevens를 빼면 \"끊지 않고\"를 말하는 곳이 Hugill뿐이다. 판정은 T2 기준을 채워 남겼지만 이 낱말의 근거는 하나다.",
"- DBS-I-015(익스텐션의 C1)는 독립으로 두었다. 두 페이지에 8낱말 같은 문자열이 없다. Stevens의 \"(C0)\"는 익스텐션을 이름으로 말하지는 않는다.","",
"## 공통 지식과 규칙","",
"- BOW-07(레가토·데타셰·스타카토): 비올라와 첼로가 보류가 되어 공통에서 뺐다. BOW-09: 바이올린은 남은 주장으로만 확인되어 조건부로 적었다.",
"- BOW-12, 13, 14는 바뀌지 않았다. BOW-14는 Stevens를 쓰지 않는다.",
"- 내려간 3개에 기댄 작곡 규칙은 없다. `technique_availability.json`의 해당 항목은 \"미확인\"으로 바꿨다.","",
"## 다시 올리는 길","",
"독립 검토는 처음 문장 셋을 모두 고치라고 했고 아래 문장을 주었다. 이 문장은 다시 검토받지 못했다. 그래서 승인하지 않았다.","",
"- VLN-I-051: 손가락 트레몰로는 두 음을 트릴처럼 빠르게 번갈아 내는 연주법이며, 온음보다 넓은 음정도 쓸 수 있다.",
"- VLA-I-033, VCL-I-039: 레가토는 이음줄 안의 음들을 매끄럽게 잇는 연주법이다.","",
"## 주장별 표","","단체 수는 비백과 그룹의 수다. 결과의 \"유지\"는 이전 판정 그대로라는 뜻이다.","",
"| 주장 | 이전 판정 | 분류 | 단체 전 | 단체 후 | 결과 | 규칙 | 공통 |","|---|---|---|---|---|---|---|---|"]
n=lambda x:x['non_encyclopedic'] if isinstance(x['non_encyclopedic'],int) else len(x['non_encyclopedic'])
for r in a['rows']:
  o.append(f"| {r['claim']} | {r['verdict_before']} | {r['status']} | {n(r['independent_before'])} | {n(r['independent_after'])} | {'유지' if r['still_meets_tier'] else '**보류**'} | {', '.join(r['rules']) or '-'} | {', '.join(r['common']) or '-'} |")
o+=["","## 본문의 대조","","Stevens와 Hugill의 본문은 보관한 해시와 같다. 위키백과와 mymusictheory 일부는 그사이 바뀌었다. 더블베이스의 Stevens 세 페이지는 글자 인식 결과가 달라 DBS-I-049의 인용문 하나를 찾지 못했다. TD-46과 같은 까닭으로 보이지만 확인하지 않았다."]
(I/'IKE_BOWED_SOURCE_AUDIT.md').write_text('\n'.join(o)+'\n')

(I/'double_bass_c/HANDOFF.md').write_text('''# 저음 C 익스텐션 프로필: 다음 단계로 이관 (P2-F.1)

**상태: 만들지 않음. 승인도 배포도 하지 않았다.** 사용량이 본 작업 중단선에 닿아 비교 검토를 열 수 없었다. 익스텐션은 우선순위 7번(마지막)이다.

## 끝난 것

- 블라인드 질문 11개와 답(`blind_questions.json`, `blind.json`). 새 토큰 44,994
- 자료 모음 45개(`source_pool.json`). 새로 찾으려던 27개 주소는 막혔거나 없는 주소라 하나도 더하지 못했다
- 음역 계산: 더해지는 음 C1~D#1(24~27), 잃는 음 없음. 23~67의 겹음 990쌍 가운데 새로 배정되는 것 140쌍. 줄 진동수만으로 따로 세어도 140쌍이다(`tests/test_ike_p2f1_tools.py`)

140쌍은 줄 배정이 가능하다는 계산이다. 손으로 짚을 수 있다는 뜻이 아니다. 자료에는 익스텐션의 겹음을 말한 곳이 없었다.

## 답에서 나온 구상(검토 전)

| 내용 | 블라인드 답 | 후보 상태 |
|---|---|---|
| 가장 낮은 음 C1 | 자료 있음 | 승인 후보 |
| 가장 낮은 줄을 늘리는 구조(줄 수가 아님) | 자료 있음 | 승인 후보 |
| E1 아래 반음 모두 | 한 곳과 백과 | 승인 또는 조건부 후보 |
| 장치의 종류, 빠른 전환, 닫았을 때의 최저음 | 백과뿐이거나 부족 | 보류 후보 |
| 겹음, 글리산도, 트릴, 비브라토, 하모닉스 | 자료 없음 | 보류 후보 |

기본 프로필에서 덮어야 할 규칙은 DBS-R-01, 02, 04, 16이다. DBS-R-02는 이번에 문장이 바뀌어 재검토를 기다린다.

## 다음에 할 일

주장과 규칙 작성, 비교 검토 1회, 재검토, `ike_profile.py`로 상속 확인. 그 전까지 익스텐션 음은 기본 프로필의 DBS-R-01·02가 다룬다.
''')

p=Path('docs/TECHNICAL_DEBT.md');s=p.read_text().split('\n')
add={
'TD-71':' **P2-F.1에서 다시 남.** IKE 시험 두 묶음과 함께 돌린 CTest에서 한 번, 같은 부하의 gdb 반복 16번 가운데 2번. 세 번 중 gdb로 잡은 두 번은 모두 `Engine::workerLoop`이 끝나면서 `workerExited_`를 읽는 자리다. 코드로 본 원인 후보: 작업 스레드가 `workGen_`을 처음 읽기 전에 `stopWorkers`가 값을 올리면 스레드는 멈춤 신호를 놓치고 계속 기다린다. 소멸자가 10초 뒤 스레드를 떼어 놓고 엔진을 해제하면 해제된 메모리를 읽는다. 추정이고 재현 시험으로 확인하지 않았다. 본체라 고치지 않았다. 고칠 후보: 기다리기 전에 `workerStop_`을 보거나 시작 세대를 만들 때 넘겨준다.',
'TD-72':' **닫음(P2-F.1).** 도구가 WAV를 바이트 그대로 옮기고 smpl 차이가 있으면 멈춘다. 20초 렌더로 확인했다. 다시 재도 P2-F의 PASS/WARN/FAIL은 바뀌지 않았다. 비올라·첼로 독주, 베이스 독주, 합주 트레몰로·피치카토에는 smpl이 없어 영향이 없다.',
'TD-73':' **닫음(P2-F.1).** 음이름을 `ike_notes.py`로 읽는다. 시험 있음.',
'TD-74':' **부분(P2-F.1).** 34개를 감사해 3개를 보류로 내렸고 BOW-07을 공통에서 뺐다([감사](ike/IKE_BOWED_SOURCE_AUDIT.md)). BOW-14는 영향이 없다. 좁힌 문장 3개의 재검토가 남았다(TD-78).',
'TD-75':' P2-F.1에서 음원은 바꾸지 않았고 상태도 그대로다.',
'TD-76':' **부분(P2-F.1).** 보완 명세 [IKE_PITCH_SUPPLEMENT.md](ike/IKE_PITCH_SUPPLEMENT.md)와 판정 도구를 만들었다. 25건의 원래 판정(미확인)은 그대로다. 음원 명세의 다음 판은 사용자 승인이 있어야 하므로 열어 둔다.',
'TD-77':' P2-F.1에서 바뀐 것은 없다.'}
out=[]
for l in s:
  m=re.match(r'\| (TD-7[1-7]) \|',l)
  if m and 'P2-F.1' not in l: l=re.sub(r' \|\s*$',lambda _:add[m[1]]+' |',l)
  out.append(l)
  if m and m[1]=='TD-77':
    out+=['| TD-78 | IKE | 재검토를 받지 못한 규칙 6개와 주장 3개 | DBS-R-02·13은 독립 검토가 준 문장으로 고쳤고, DBS-R-03·06·08·11은 덧붙임에 단체 이름을 더했다. VLN-I-051, VLA-I-033, VCL-I-039의 좁힌 문장도 있다. P2-F.1의 사용량이 중단선에 닿아 다시 읽지 못했다. 승인이나 제품 적용 후보로 쓰지 않는다. 닫는 조건: 독립 재검토 |',
    '| TD-79 | IKE | 저음 C 익스텐션 프로필 없음 | 블라인드 답과 음역 계산까지 끝났다([이관 기록](ike/double_bass_c/HANDOFF.md)). 주장과 규칙은 쓰지 않았다. 닫는 조건: 비교 검토를 거친 프로필 |',
    '| TD-80 | IKE | 규칙 검증기가 뜻을 읽지 못함 | `ike_rule_check.py`는 조건·이름·값·연결의 누락을 찾는다. 형식이 맞고 뜻만 틀린 규칙 3개는 하나도 찾지 못했다. `check` 칸이 있는 것은 더블베이스 규칙뿐이다. 닫는 조건: 다른 악기의 규칙에 `check`를 달고, 뜻은 사람이나 독립 검토가 읽는 절차를 유지 |']
p.write_text('\n'.join(out))

p=I/'IKE_CHANGELOG.md';s=p.read_text()
if 'P2-F.1' not in s:
  p.write_text(s.replace('## P2-F 더블베이스 (2026-12-26)','''## P2-F.1 더블베이스 보완 검증 (2026-12-26)

내용과 결과는 [IKE_P2F1_REPORT.md](IKE_P2F1_REPORT.md), 계획은 [IKE_P2F1_PLAN.md](IKE_P2F1_PLAN.md).

- 앞선 악기의 판정을 바꿨다. VLN-I-051, VLA-I-033, VCL-I-039가 승인에서 보류로 내려갔다. 근거와 영향은 [IKE_BOWED_SOURCE_AUDIT.md](IKE_BOWED_SOURCE_AUDIT.md). 이전 배포본은 `archive/p2f1_before/`에 있다.
- `common/bowed_strings.json`에서 BOW-07을 공통에서 뺐다. BOW-09의 바이올린은 조건부다.
- 더블베이스 규칙 28개에 `check` 칸을 달고 6개의 글을 고쳤다. 이 6개는 재검토 전이다. `rev`는 4다.
- 새 도구: `ike_overlap.py`, `ike_rule_check.py`, `ike_notes.py`, `ike_loop_check.py`, `ike_octave_judge.py`, `ike_listening_zip.py`. 고친 도구: `ike_flatten_sfz.py`(옛 판은 `archive/ike_flatten_sfz_v1.py`), `ike_octave_check.py`, `ike_validate.py`.
- 상태를 확인하던 시험 5개(`test_ike_bowed.py`, `test_ike_violin.py`, `test_ike_voices.py`)를 위의 보류에 맞췄다. 내려간 주장 하나만 빠졌는지 보는 시험을 더했다.
- 프로토콜과 음원 명세는 4판 그대로다. 저음 C 익스텐션은 다음 단계로 넘겼다. 기술 부채 TD-72·73을 닫고 TD-78~80을 더했다.

## P2-F 더블베이스 (2026-12-26)''',1))
json.dump({"schema":"ike.regression.v1","date":"2026-12-26","ike_first":{"with_cache":{"passed":563,"failed":7,"skipped":2},"without_cache":{"passed":565,"failed":5,"skipped":2},"stale_state_tests":5,"flute_cache_missing":2},"ike_after_fix":{"with_cache":{"passed":571,"failed":2,"skipped":2},"without_cache":{"passed":573,"failed":0,"skipped":2}},"remaining_failures_with_cache":["test_ike_tools.py::test_real_data_passes","test_ike_tools.py::test_damaging_any_real_claim_is_caught[인용문 한 단어 바꿈]"],"why":"캐시 폴더에 네 현악기의 본문만 있다. 플루트 본문이 없어 Q02(검증 불가) 116건이 난다. 오류 코드는 Q02뿐이다","skipped":"test_ike_patch_v4.py:59 음원이 없음","ctest":{"passed":6,"failed":1,"failed_test":"step2_engine SIGSEGV"},"step2_engine_gdb_under_load":{"runs":16,"exited_normally":14,"sigsegv":2,"where":"sonaria::Engine::workerLoop, workerExited_ 읽기"}},open(I/'p2f1/regression.json','w'),ensure_ascii=False,indent=1)
print([x['id'] for x in L('common/bowed_strings.json')['candidates'] if x['common']])
