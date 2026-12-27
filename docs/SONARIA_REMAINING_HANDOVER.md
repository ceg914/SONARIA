# 첫 실행 세션이 받은 인계 사항(2026-12-27)

지시서와 어긋나면 지시서가 먼저다. 이후 상태는 SONARIA_PROGRESS_STATE.json이 우선한다.

[예산]
- 최신 사용자 지정 계산법은 docs/ENGINE_S1_1_USAGE_REPORT.md 5행에 있다(2026-12-27, 사용자가 정함). 한도는 실행하는 세션부터 세고 앞 세션의 인계 몫은 따로 적는다. 이 지시서 6절도 최신 계산법을 우선하라고 했으므로 이번에도 그대로 쓴다. 한도는 목표 250,000, 중단선 350,000, 상한 450,000이다.
- 인계 몫은 175,000으로 어림한다. 앞 세션의 첫 응답 실측 145,199에 나머지 어림을 더했다.
- 재는 법: `python3 docs/ike/tools/ike_usage.py --main <이 세션의 jsonl> --since <시작 시각> --sessions build/ike_sessions --handover N --limit 이름=값 --next <어림> --reserve <남겨 둘 몫> --stop <한도 이름>`. 작업 명령과 따로 돌린다.
- 참고 실적: ENGINE-S1은 본 세션 약 24만, S1.1은 약 28만 5천이었고 각각 부채 하나를 다뤘다. 이번 한도로 STEP 12까지 끝나지 않을 수 있다. 뒤 단계를 얇게 훑어 완료로 적지 말고, 지시서 순서대로 앞에서부터 검증까지 마친 뒤 재개 지점을 정확히 남긴다. 긴 로그와 큰 문서를 통째로 읽지 않는다.

[상태]
- 시작 커밋 c762002cc917a01b1542cc3e66669c1a2a71c7d3. 앞 세션의 작업 트리는 깨끗했고 더 커밋하지 않는다. b298069와 3d8eb7e는 둘 다 저장소에 있다.
- MASTER_SPEC.md(38 KB)와 STEP_2_ADDENDUM.md(23 KB)는 저장소 루트에 있다. 로드맵은 MASTER_SPEC 12장(236행부터), STEP 13의 "별도 승인"은 254행, STEP 2 부록에서 확정한 결정은 18장(341행부터)이다. 13행에는 착수 범위가 STEP 1까지라는 옛 문장이 남아 있다.
- "ENGINE-S2"는 저장소 어디에도 없다. SONARIA_REMAINING_PLAN과 SONARIA_PROGRESS_STATE도 아직 없다.
- 열린 부채는 docs/TECHNICAL_DEBT.md에 있고 각 줄의 둘째 칸이 단계다.

[푸시]
- 지시서는 커밋까지 시키고 무단 푸시를 금한다. 이 세션의 설정은 claude/great-goodall-dmc1fl을 작업 브랜치로 정하고 그곳에 푸시하게 한다. 앞 단계들도 모두 이 브랜치에만 푸시했다. 이 컨테이너는 임시라 푸시하지 않은 커밋은 세션이 끝나면 사라지고, Windows CI는 푸시해야 돈다.
- 이 브랜치 밖의 푸시, 강제 푸시, 기본 브랜치 병합, PR, 태그, 릴리스, 외부 배포는 하지 않는다. 사용자가 푸시를 원하지 않는다고 하면 따른다.

[사용자 결정이 필요해 스스로 정하지 않는 것]
- TD-28: S2-05i의 남은 음 판정 규칙(사용자 승인 필요). TD-49: Sonatina의 CC Sampling Plus 1.0 음원 채택. T19 계열 판정 기준 개정(MASTER_SPEC 285행). STEP 13 구현. AI 유료 호출(TD-07). 이런 것은 PENDING_APPROVAL로 두고 독립 작업을 이어 간다.
- 청취는 사용자가 한 적이 없다. 어떤 악기도 청취 통과로 적지 않는다. 더블베이스 등 새 IKE 악기 조사, 이전 악기 판정의 소급 변경, P0-B 비교 실험은 하지 않는다. 악기 데이터는 docs/ike의 승인본을 읽어 쓴다.
- 개발에는 Gemini, Codex, Orca를 부르지 않는다. 제품의 공급자 어댑터는 모의 서버로 시험한다.

[엔진: 앞 세션이 직접 확인한 것]
- c762002를 이 저장소에서 빌드해 test_engine_concurrency, 그 ASan판, test_engine_shutdown이 통과했고 tests/step2/test_s2_shutdown_race.py 17개가 통과했다.
- 같은 동시성 시험을 수정 전 엔진(e04213d)에 이어 붙여 3번씩 돌렸다. mid_render, start_stop, slow_backend는 모두 세그폴트, stuck_worker는 모두 실패, double_shutdown은 일반 빌드에서 2번 abort, 1번 25초 timeout이었다. S1.1 보고서 4장은 double_shutdown이 일반 빌드 20회에서는 나지 않았다고 적었다. 시험 4개를 동시에 돌린 조건 차이로 보인다.
- e04213d는 소유 부분을 동작 그대로 engine_handle.hpp로 옮긴 커밋이라, 수정 전 동작을 새 시험으로 잴 때 b298069보다 쓰기 쉽다. b298069에는 이 헤더가 없다.
- 호출마다 드는 잠금 비용과 블록 처리 시간은 S1.1에서 재지 않았다. 이번 3절에서 잴 항목이다. S1에서 쓴 측정 도구와 렌더 해시 도구는 docs/engine_s1_evidence, docs/engine_s1_1_evidence에 있다.
- 최근 CI(3d8eb7e)의 실패 목록은 b298069 이전과 같다. Windows는 S2-09a, S2-09d, S2A-01, S2A-13이고 Linux는 T17-R1, S2-09a, S2A-01이다. S2A-01은 VSCO 음원이 없으면 실패한다.

[빌드와 시험]
- 새 컨테이너에는 빌드가 없다. 순서는 .github/workflows/sonaria-linux.yml에 있다(apt 패키지, requirements/dev.txt, sfizz 태그 1.2.3과 서브모듈, liquidsfz 커밋 4cc901d, cmake -G Ninja로 build/native). 소스는 저장소 밖에 받는다.
- pytest는 step0, step1, step2 차례로 돌린다. S2-01과 S2-02가 앞 단계의 결과 파일을 읽는다. S2-07g는 5분 가까이 걸리니 단독으로 돌린다. 서로 기대지 않는 시험은 나눠 동시에 돌리되, 시간을 재는 시험은 단독으로 돌린다. ui/ 코드에는 한글 문구를 직접 두지 않는다(S1-10b).

[Windows와 외부 자료]
- 앞 세션이 확인했을 때 사용자의 PC에는 클라우드 세션이 쓸 수 있는 폴더가 없었다. SONARIA 폴더도 목록에 없었다. 실제 Windows PC와 장치 시험은 BLOCKED로 적고 독립 작업을 이어 간다. 사용자가 스크립트 결과를 주면 그때 반영한다.
- 음원 저장소나 SONATLAS 저장소가 필요하면 이 세션에서 접근을 확인한다. 다른 SONA 제품의 저장소는 읽기만 하고 바꾸지 않는다. 앞 세션이 받은 접근 허용은 넘어오지 않는다.

[계속 지킬 것]
- 사용자의 이메일과 이름을 외부로 보내지 않는다. 마지막 보고 때 최종 보고서를 사용자에게 파일로 보낸다.
