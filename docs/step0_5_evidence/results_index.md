STEP 0.5에서 실행(또는 다시 실행)한 결과. 경로는 `<repo>`(저장소), `~`(사용자 홈), `<src>`(외부 소스)로 바꿨다. STEP 0에만 실행한 결과는 `docs/step0_evidence/`에 있다.

| 결과 파일 | 상태 | 기록 시각 | 명령 |
|---|---|---|---|
| BENCH | PASS | 2026-12-01T02:34:11+0000 | `python tools/run_benchmarks.py` |
| RT_ALLOC_R1 | PASS | 2026-12-01T02:47:12+0000 | `python tools/run_rt_alloc_probe.py` |
| SFZ_COMPAT | PASS | 2026-12-01T02:38:14+0000 | `python tools/sfz_compat.py` |
| T02 | PASS | 2026-12-01T02:48:31+0000 | `pytest tests/step0/test_t02_bindings.py` |
| T03 | PASS | 2026-12-01T02:48:37+0000 | `pytest tests/step0/test_t03_t05_synthesis.py -k t03` |
| T04 | PASS | 2026-12-01T02:49:03+0000 | `pytest tests/step0/test_t03_t05_synthesis.py -k t04` |
| T05_liquidsfz | PASS | 2026-12-01T02:49:04+0000 | `pytest tests/step0/test_t03_t05_synthesis.py -k t05_liquidsfz` |
| T05_sfizz | PASS | 2026-12-01T02:49:03+0000 | `pytest tests/step0/test_t03_t05_synthesis.py -k t05_sfizz` |
| T06 | PASS | 2026-12-01T02:49:21+0000 | `pytest tests/step0/test_t06_multitrack.py` |
| T08_R1 | PASS | 2026-12-01T02:50:30+0000 | `pytest tests/step0/test_t08_r1_timing.py` |
| T08_timing | FAIL | 2026-12-01T02:50:38+0000 | `pytest tests/step0/test_t08_timing.py` |
| T08_wav | PASS | 2026-12-01T02:50:39+0000 | `pytest tests/step0/test_t08_timing.py` |
| T09_virtual | PASS | 2026-12-01T02:52:45+0000 | `python tools/run_realtime_step0.py t09` |
| T10 | PASS | 2026-12-01T02:50:40+0000 | `pytest tests/step0/test_t10_library.py` |
| T13 | PASS | 2026-12-01T02:50:40+0000 | `pytest tests/step0/test_t13_t14_ai.py -k t13` |
| T13_R1 | PASS | 2026-12-01T02:50:40+0000 | `pytest tests/step0/test_t13_r1_api_specs.py` |
| T14 | PASS | 2026-12-01T02:50:40+0000 | `pytest tests/step0/test_t13_t14_ai.py -k t14` |
| T15 | PASS | 2026-12-01T02:50:40+0000 | `pytest tests/step0/test_t15_storage.py` |
| T16 | BLOCKED | 2026-12-01T02:50:49+0000 | — |
| T16_sanity | PASS | 2026-12-01T02:50:49+0000 | `pytest tests/step0/test_t16_loudness.py` |
| T17 | PASS | 2026-12-01T02:50:50+0000 | `pytest tests/step0/test_t17_t18_theme_ui.py` |
| T17_R1 | PASS | 2026-12-01T02:50:50+0000 | `pytest tests/step0/test_t17_r1_theme_contrast.py` |
| T18 | PASS | 2026-12-01T02:50:50+0000 | `pytest tests/step0/test_t17_t18_theme_ui.py` |
| T19_R1 | FAIL | 2026-12-01T02:41:07+0000 | `python tools/run_t19_r1.py` |
| T19_R1_superseded_keyswitch_bug (첫 실행, 플루트 표 측정 오류로 대체됨) | FAIL | 2026-12-01T02:11:42+0000 | `python tools/run_t19_r1.py` |
| T20 | PASS | 2026-12-01T02:50:51+0000 | `pytest tests/step0/test_t20_scheduling.py` |
| T21 | PASS | 2026-12-01T02:52:14+0000 | `python tools/run_realtime_step0.py t21` |
| T_ILC_engine | PASS | 2026-12-01T02:50:55+0000 | `pytest tests/step0/test_t21_r1_compensation.py` |
