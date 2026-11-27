# 악기 음원 출처 조사 (STEP 0)

- 조사일: 2026-11-27
- 38종은 **목표 목록**이다. 아래 표는 설치나 음원 확보가 끝났다는 뜻이 아니다.
- 표의 GM 프리셋 이름, VSCO 2 CE 파일, VCSL 폴더는 손으로 적지 않았다. `tools/gen_instrument_table.py`가 실제 SoundFont 프리셋 목록과 두 저장소의 파일 목록(git 트리)에서 뽑았다.
- "대체"는 범용 GM 음색이나 다른 악기로 흉내 낸다는 뜻이다. 실제 개별 녹음과 구분해서 쓴다.

## 1. 후보 라이브러리

| 라이브러리 | 형식 | 라이선스(원문 확인) | 확인한 버전/커밋 | 성격 |
|---|---|---|---|---|
| FluidR3 GM | SF2, 128 GM + 드럼(프리셋 189개) | MIT (Ubuntu `fluid-soundfont-gm` copyright) | 3.1-5.3 | 범용 GM. 미리 듣기·대체 음색 |
| MuseScore General Lite | SF3(Ogg Vorbis 압축), 프리셋 311개 | MIT, 일부 PD/CC0 (Ubuntu copyright) | 0.2.1-1 | 범용 GM. 피아노는 다층 velocity |
| VSCO 2 CE | SFZ + WAV(44.1 kHz) | CC0-1.0 (저장소 LICENSE) | SFZ 브랜치 6dd651d | 실제 녹음. 오케스트라 악기 중심, 키스위치 포함 |
| VCSL | WAV(SFZ판은 별도 브랜치·릴리스) | CC0-1.0 (저장소 LICENSE) | master c1ea7bc(2026-01-14), WAV 4,231개 | 실제 녹음. 하프시코드·리코더·오카리나·칼림바 등 |
| TimGM6mb | SF2 | GPL-2 | 1.3-5 | 소형 GM. 재배포 조건이 까다로워 제품 후보에서 제외 권장 |
| SFZ Instruments(sfzinstruments.github.io) | SFZ | 악기마다 다름 | 미조사 | 추가 탐색 후보(STEP 3) |

## 2. 상태 정의

| 상태 | 뜻 |
|---|---|
| 조사만 | 파일 목록이나 프리셋 이름으로 존재만 확인. 받지 않음 |
| 로딩 | 실제 파일을 받아 엔진에 올림 |
| 렌더 | 엔진으로 소리를 만들어 수치 검사(피크, velocity, 감쇠 등) 통과 |
| 청취 | 사람이 들어 봄 — **이번 단계에서는 어떤 악기도 청취하지 않았다** |
| 미확보 | 쓸 만한 실제 녹음 후보를 찾지 못함 |
| 대체 | 목표 악기와 다른 음색으로 근사 |

## 3. 확보·시험한 파일

| 악기 | 파일 | 엔진 | 상태 | 확인된 연주 기능 |
|---|---|---|---|---|
| 그랜드 피아노(대체 GM) | FluidR3_GM.sf2 프리셋 0 | FluidSynth | 렌더 | velocity 5단계 RMS 단조 증가, 중심 주파수 변화 없음(단일 레이어로 보임), CC64·피치 벤드 동작 |
| 오르골(대체 GM) | FluidR3_GM.sf2 프리셋 10, MuseScore_General_Lite.sf3 프리셋 10 | FluidSynth | 렌더 | SF3 오르골은 CC64 효과가 거의 없음(-2.2 dB) |
| 파이프 오르간(대체 GM) | FluidR3_GM.sf2 프리셋 19 | FluidSynth | 렌더 | 지속음, 피치 벤드 오차 -1.7 cents |
| 피아노(SF3) | MuseScore_General_Lite.sf3 프리셋 0 | FluidSynth | 렌더 | velocity에 따라 중심 주파수 453→1213 Hz(다층 레이어), 음역 밖 키 무음 |
| 콘서트 하프 | VSCO 2 CE `Harp.sfz` + WAV 23개 | sfizz, liquidsfz | 렌더 | 단일 velocity 레이어, 키 28~101, 릴리스 12초, 음역 밖 무음 |
| 플루트 | VSCO 2 CE `Flute-KS.sfz` + WAV 94개 | sfizz, liquidsfz | 렌더 | 키스위치 4종(C2 지속·C#2 비브라토·D2 표현·D#2 스타카토), velocity 레이어 전환(80 부근에서 음색 변화), 스타카토 라운드 로빈, **샘플 루프 없음 → 약 10초 뒤 무음** |

각 파일의 SHA-256과 크기는 `artifacts/step0/instrument_hashes.txt`에 있다(아래 4장에 요약).

## 4. 38종 대응표

GM 번호는 0부터 센 프로그램 번호다. FluidR3·MuseScore 열은 그 번호의 실제 프리셋 이름이다(엔진으로 로드해 조회).
VSCO 2 CE 열은 SFZ 브랜치에 그 파일이 있다는 뜻이고, VCSL 열은 master 브랜치의 폴더 이름이다. 모두 이번에 받지 않았으면 "조사만"이다.

| 팩 | 목표 악기 | GM | FluidR3 프리셋 | MuseScore 프리셋 | VSCO 2 CE (CC0) | VCSL (CC0) | 상태 | 비고 |
|---|---|---|---|---|---|---|---|---|
| Cathedral Keys | 그랜드 피아노 | 0 | Yamaha Grand Piano | Grand Piano | — | Grand Piano, Kawai<br>Grand Piano, Kawai - Legacy<br>Grand Piano, Steinway B | 렌더(GM 대체) |  |
| Cathedral Keys | 업라이트 피아노 | — | — | — | UprightPiano.sfz | Upright Piano, Knight<br>Upright Piano, Yamaha | 조사만(실녹음 후보 있음) | GM에 업라이트 없음 |
| Cathedral Keys | 파이프 오르간 | 19 | Church Organ | Church Organ | OrganLoud.sfz | Pipe Organ | 렌더(GM 대체) |  |
| Cathedral Keys | 하프시코드 | 6 | Harpsichord | Harpsichord | — | Harpsichord, English<br>Harpsichord, Flemish<br>Harpsichord, French<br>Harpsichord, Italian | 조사만(실녹음 후보 있음) |  |
| Celestial Chimes | 오르골 | 10 | Music Box | Music Box | — | — | 렌더(GM 대체, SF2·SF3) |  |
| Celestial Chimes | 칼림바 | 108 | Kalimba | Kalimba | — | Kalimba, Kenya<br>Kalimba, Tanzania | 조사만(실녹음 후보 있음) |  |
| Celestial Chimes | 첼레스타 | 8 | Celesta | Celesta | — | — | 대체만 가능(실녹음 미확보) |  |
| Celestial Chimes | 글로켄슈필 | 9 | Glockenspiel | Glockenspiel | Glockenspiel.sfz | Glockenspiel<br>Tubular Glockenspiel | 조사만(실녹음 후보 있음) |  |
| Celestial Chimes | 비브라폰 | 11 | Vibraphone | Vibraphone | — | Vibraphone | 조사만(실녹음 후보 있음) |  |
| Silken Strings | 콘서트 하프 | 46 | Harp | Harp | Harp.sfz | Concert Harp | 렌더(VSCO 실녹음) |  |
| Silken Strings | 포크 하프 | — | — | — | — | Folk Harp | 조사만(VCSL 실녹음 후보) | GM은 하프 1종(46)뿐 |
| Silken Strings | 어쿠스틱 기타 | 25 | Steel String Guitar | Steel String Guitar | — | — | 대체만 가능(실녹음 미확보) |  |
| Silken Strings | 클래식 기타 | 24 | Nylon String Guitar | Nylon String Guitar | — | — | 대체만 가능(실녹음 미확보) |  |
| Silken Strings | 바이올린 | 40 | Violin | Violin | SViolin-KS.sfz | — | 조사만(실녹음 후보 있음) | VSCO는 독주 바이올린 |
| Silken Strings | 비올라 | 41 | Viola | Viola | ViolaEns-KS.sfz | — | 조사만(실녹음 후보 있음) | VSCO는 앙상블(독주 아님) |
| Silken Strings | 첼로 | 42 | Cello | Cello | CelloEns-KS.sfz | — | 조사만(실녹음 후보 있음) | VSCO는 앙상블(독주 아님) |
| Sylvan Winds | 플루트 | 73 | Flute | Flute | Flute-KS.sfz | — | 렌더(VSCO 실녹음) |  |
| Sylvan Winds | 오카리나 | 79 | Ocarina | Ocarina | — | Ocarina, Small<br>Ocarina, Typical | 조사만(실녹음 후보 있음) |  |
| Sylvan Winds | 리코더 | 74 | Recorder | Recorder | — | Baroque Alto Recorder<br>Baroque Bass Recorder<br>Baroque Soprano Recorder<br>Baroque Tenor Recorder | 조사만(실녹음 후보 있음) |  |
| Sylvan Winds | 팬플루트 | 75 | Pan Flute | Pan Flute | — | — | 대체만 가능(실녹음 미확보) |  |
| Sylvan Winds | 클라리넷 | 71 | Clarinet | Clarinet | Clarinet-KS.sfz | — | 조사만(실녹음 후보 있음) |  |
| Sylvan Winds | 오보에 | 68 | Oboe | Oboe | OboeSusVib.sfz | — | 조사만(실녹음 후보 있음) |  |
| Ancient Kingdom | 류트 | — | — | — | — | — | 미확보 | GM에 없음. 나일론 기타(24) 등으로 대체 필요 |
| Ancient Kingdom | 리라 | — | — | — | — | — | 미확보 | GM에 없음. 하프(46)·고토(107) 등으로 대체 필요 |
| Ancient Kingdom | 만돌린 | — | — | — | — | — | 미확보 | GM에 없음 |
| Ancient Kingdom | 덜시머 | 15 | Dulcimer | Dulcimer | — | Psaltery, Bowed and Plucked | 조사만(실녹음 후보 있음) | GM 15는 해머드 덜시머. VCSL Psaltery는 같은 악기가 아님(대체 후보) |
| Ancient Kingdom | 백파이프 | 109 | BagPipe | Bagpipe | — | — | 대체만 가능(실녹음 미확보) |  |
| Royal Orchestra | 호른 | 60 | French Horns | French Horns | FHornSus.sfz | — | 조사만(실녹음 후보 있음) |  |
| Royal Orchestra | 트럼펫 | 56 | Trumpet | Trumpet | TrumpetSus.sfz | — | 조사만(실녹음 후보 있음) |  |
| Royal Orchestra | 트롬본 | 57 | Trombone | Trombone | TromboneSus.sfz | — | 조사만(실녹음 후보 있음) |  |
| Royal Orchestra | 튜바 | 58 | Tuba | Tuba | TubaSus.sfz | — | 조사만(실녹음 후보 있음) |  |
| Royal Orchestra | 팀파니 | 47 | Timpani | Timpani | Timpani.sfz | Timpani 1<br>Timpani 2 | 조사만(실녹음 후보 있음) |  |
| Royal Orchestra | 튜블러 벨 | 14 | Tubular Bells | Tubular Bells | TubularBells.sfz | Tubular Bells 1<br>Tubular Bells 2<br>Tubular Bells 3 - Legacy | 조사만(실녹음 후보 있음) |  |
| Ethereal Voices | 혼성 합창 | 52 | Ahh Choir | Choir Aahs | — | — | 대체만 가능(실녹음 미확보) | GM 52 Choir Aahs(합창 '아' 모음 대체) |
| Ethereal Voices | 여성 합창 | 52 | Ahh Choir | Choir Aahs | — | — | 대체만 가능(실녹음 미확보) | 성부 구분 없는 GM 대체 |
| Ethereal Voices | 남성 합창 | 52 | Ahh Choir | Choir Aahs | — | — | 대체만 가능(실녹음 미확보) | 성부 구분 없는 GM 대체 |
| Ethereal Voices | 앰비언트 패드 | 89 | Warm Pad | Warm Pad | — | — | 대체만 가능(실녹음 미확보) | GM 88~95 신스 패드(합성음) |
| Ethereal Voices | 드론 | — | — | — | — | — | 미확보 | 전용 패치 없음. 패드 지속음 또는 합성 생성 필요 |

집계(38종): 렌더 확인 5종(그중 실녹음 2종: 하프·플루트), 실녹음 후보는 있으나 받지 않은 "조사만" 20종, GM 대체만 가능 9종, GM 대체도 없는 미확보 4종. 청취는 0종이다.

## 5. 실녹음 후보가 없는 악기

- 오르골, 첼레스타, 어쿠스틱·클래식 기타, 팬플루트, 백파이프: VSCO 2 CE와 VCSL 목록에 없다. GM 대체음만 확인했다.
- 류트, 리라, 만돌린, 드론: GM에도 전용 프로그램이 없다. 대체 음색을 정하거나 다른 CC0/허용 라이선스 음원을 찾아야 한다(STEP 3).
- 합창 3종: GM 52(Choir Aahs) 하나로 성부 구분 없이 대체된다. 성부별 실녹음 합창은 후보를 찾지 못했다.
- 비올라·첼로: VSCO 2 CE에는 앙상블 녹음만 있다. 독주 음색이 필요하면 다른 출처가 필요하다.

## 6. 최소 음원 확보 전략(제안)

1. STEP 3 1차: VSCO 2 CE(SFZ, CC0)에서 하프·플루트·클라리넷·오보에·호른·트럼펫·트롬본·튜바·팀파니·튜블러 벨·글로켄슈필·업라이트 피아노·오르간·바이올린을 받는다. 라이선스가 CC0라 재배포 제약이 가장 적다.
2. VCSL(CC0)에서 하프시코드·리코더·오카리나·칼림바·비브라폰·포크 하프·그랜드 피아노를 받는다. VCSL SFZ판(sfz 브랜치·릴리스)과 WAV 원본 중 어느 쪽을 쓸지 정한다.
3. 나머지는 FluidR3 GM 대체음으로 시작하고 UI에 "대체 음색"으로 표시한다.
4. 받는 파일마다 SHA-256, 출처 URL, 커밋, 라이선스 원문을 라이브러리 인덱스에 기록한다(T10 PoC 구조).
5. 실녹음 샘플의 체감 시작 지연(VSCO 하프는 50% 크기까지 중앙값 35.6 ms)을 패치별로 측정해 PatchCapabilities에 기록한다.

## 7. 확보 파일 해시(요약)

전체 목록: `artifacts/step0/instrument_hashes.txt`(125개 파일, Git 제외).

| 파일 | 크기(바이트) | SHA-256 |
|---|---:|---|
| VSCO 2 CE Harp.sfz | 2475 | `25b553eb756a94f833b1cc1239fe3e6dced3ebc83335bac95d05c951589f7da9` |
| VSCO 2 CE Flute-KS.sfz | 11392 | `50efda1bbf119c51efd0535e9b1b590bd951df9955567ccd2b73b3153d4acb1d` |
| VSCO 2 CE VSCO LICENSE | 6555 | `36ffd9dc085d529a7e60e1276d73ae5a030b020313e6c5408593a6ae2af39673` |
| FluidR3_GM.sf2 | 148398306 | `74594e8f4250680adf590507a306655a299935343583256f3b722c48a1bc1cb0` |
| MuseScore_General_Lite.sf3 | 39978561 | `916aaca6b0eb9f9083eb42399614acb2ff4ec72ce28dffff1814592a9696b479` |
| TimGM6mb.sf2 | 5969788 | `c5378b62028c920cb11e4803327983fee2f2cdff5dc89c708e39da417e51c854` |

VSCO 하프·플루트 폴더 전체: WAV 117개, 155,813,012바이트.
