| 결과 파일 ID | 상태 | 기록 시각 | 명령 |
|---|---|---|---|
| T02 | PASS | 2026-11-27T13:12:42+0000 | `pytest tests/step0/test_t02_bindings.py` |
| T03 | PASS | 2026-11-27T13:12:50+0000 | `pytest tests/step0/test_t03_t05_synthesis.py -k t03` |
| T04 | PASS | 2026-11-27T13:13:23+0000 | `pytest tests/step0/test_t03_t05_synthesis.py -k t04` |
| T05_liquidsfz | PASS | 2026-11-27T13:13:26+0000 | `pytest tests/step0/test_t03_t05_synthesis.py -k t05_liquidsfz` |
| T05_sfizz | PASS | 2026-11-27T13:13:24+0000 | `pytest tests/step0/test_t03_t05_synthesis.py -k t05_sfizz` |
| T06 | PASS | 2026-11-27T13:13:48+0000 | `pytest tests/step0/test_t06_multitrack.py` |
| T07_null | FAIL | 2026-11-27T12:55:57+0000 | `python tools/run_realtime_step0.py t07 --minutes 10.0 --block 256` |
| T07_null_3min_cpu | FAIL | 2026-11-27T13:03:07+0000 | `python tools/run_realtime_step0.py t07 --minutes 3.0 --block 256` |
| T07_null_rt_3min | FAIL | 2026-11-27T13:00:05+0000 | `python tools/run_realtime_step0.py t07 --minutes 3.0 --block 256 --rt` |
| T07_null_run1_concurrent_load | FAIL | 2026-11-27T12:41:22+0000 | `python tools/run_realtime_step0.py t07 --minutes 10.0 --block 256` |
| T07_null_sweep_1024 | FAIL | 2026-11-27T13:11:31+0000 | `python tools/run_realtime_step0.py t07 --minutes 1.0 --block 1024 --rt` |
| T07_null_sweep_128 | FAIL | 2026-11-27T13:08:27+0000 | `python tools/run_realtime_step0.py t07 --minutes 1.0 --block 128 --rt` |
| T07_null_sweep_2048 | PASS | 2026-11-27T13:12:33+0000 | `python tools/run_realtime_step0.py t07 --minutes 1.0 --block 2048 --rt` |
| T07_null_sweep_256 | FAIL | 2026-11-27T13:09:28+0000 | `python tools/run_realtime_step0.py t07 --minutes 1.0 --block 256 --rt` |
| T07_null_sweep_512 | FAIL | 2026-11-27T13:10:30+0000 | `python tools/run_realtime_step0.py t07 --minutes 1.0 --block 512 --rt` |
| T08_timing | FAIL | 2026-11-27T13:13:58+0000 | `pytest tests/step0/test_t08_timing.py` |
| T08_wav | PASS | 2026-11-27T13:13:58+0000 | `pytest tests/step0/test_t08_timing.py` |
| T09_virtual | PASS | 2026-11-27T13:15:42+0000 | `python tools/run_realtime_step0.py t09` |
| T10 | PASS | 2026-11-27T13:13:59+0000 | `pytest tests/step0/test_t10_library.py` |
| T12 | PASS | 2026-11-27T13:06:31+0000 | `<analysis-venv>/bin/python tools/run_analysis_step0.py` |
| T13 | PASS | 2026-11-27T13:13:59+0000 | `pytest tests/step0/test_t13_t14_ai.py -k t13` |
| T14 | PASS | 2026-11-27T13:13:59+0000 | `pytest tests/step0/test_t13_t14_ai.py -k t14` |
| T15 | PASS | 2026-11-27T13:13:59+0000 | `pytest tests/step0/test_t15_storage.py` |
| T16 | BLOCKED | 2026-11-27T13:14:11+0000 | `` |
| T16_sanity | PASS | 2026-11-27T13:14:11+0000 | `pytest tests/step0/test_t16_loudness.py` |
| T17 | PASS | 2026-11-27T13:14:11+0000 | `pytest tests/step0/test_t17_t18_theme_ui.py` |
| T18 | PASS | 2026-11-27T13:14:11+0000 | `pytest tests/step0/test_t17_t18_theme_ui.py` |
| T19 | FAIL | 2026-11-27T13:05:00+0000 | `python tools/render_step0_fixtures.py` |
| T20 | PASS | 2026-11-27T13:14:13+0000 | `pytest tests/step0/test_t20_scheduling.py` |
| T21 | PASS | 2026-11-27T13:15:03+0000 | `python tools/run_realtime_step0.py t21` |
| T_ffmpeg_decode | PASS | 2026-11-27T13:06:50+0000 | `<analysis-venv>/bin/python tools/run_analysis_step0.py` |
