# A. 작곡 규칙 여섯
기본 대상: 표준 조율(E-A-D-G), 익스텐션 없는 관현악 4현 더블베이스. 음은 나는 음(MIDI, 60=C4), 적는 음은 12반음 높다. 가장 낮은 개방현은 28(E1).
강제 수준: hard 어기면 고침, conditional 조건을 보이고 경고, advisory 제안만. 편성: solo 한 연주자, section 합주, both 둘 다. 규칙은 모두 실제 악기의 이야기이고 음원이 그 음을 내는지는 말하지 않는다.

## DBS-R-02 (익스텐션) conditional, both
규칙: C1~E♭1(24~27)은 익스텐션 없는 표준 4현에는 없고, 저음 C 익스텐션이 있으면 낼 수 있는 음이라고 알린다. 모든 연주자에게 있다고 여기지 않는다.
AI가 할 일: 익스텐션이 있는지 묻는다. 없을 때를 위한 대신할 음을 함께 적자고 제안한다
덧붙임: 5현에 관한 주장(DBS-I-018, DBS-I-019)은 보류이므로 이 규칙은 5현을 판단하지 않는다.
근거: DBS-I-015, DBS-I-016

## DBS-R-03 (기보와 소리) conditional, both
규칙: 낮은음자리표의 관현악 파트는 나는 음보다 한 옥타브 높게 적는다. 테너나 높은음자리표에서는 한 옥타브 낮게 나는지 악보에 밝힌다.
AI가 할 일: 악보로 내보낼 때 12반음을 더해 적는다. 테너·높은음자리표를 쓰면 어느 쪽인지 묻는다
덧붙임: 데이터의 음은 나는 음이다. MIDI로 낼 때는 옮기지 않는다 테너·높은음자리표에서 옥타브를 밝히라는 말은 TOR의 것이다.
근거: DBS-I-003, DBS-I-009

## DBS-R-06 (합주의 화음) advisory, section
규칙: 합주 파트의 화음은 divisi로 나누어 적자고 제안한다. 한 사람이 켜는 세 음과 네 음 화음은 합주 악구에서 피한다고 알린다.
AI가 할 일: 파트를 나누는 안을 낸다. 사용자가 non div.를 적었으면 그대로 둔다
덧붙임: 나누어 맡기는 것은 Hugill, 합주에서 한 사람의 세 음·네 음 화음을 피하라는 것은 TOR의 말이다.
근거: DBS-I-028, DBS-I-043

## DBS-R-08 (자리표) advisory, both
규칙: 낮은음자리표를 기본으로 하고 높은 음역에는 테너나 높은음자리표를 제안한다.
AI가 할 일: 자리표를 바꾸면 옥타브를 어떻게 읽는지 함께 적는다
덧붙임: 다른 자리표에서 옥타브를 어떻게 읽는지 밝히라는 말은 TOR의 것이다.
근거: DBS-I-008, DBS-I-009

## DBS-R-11 (이음줄) advisory, both
규칙: 긴 이음줄은 한 활에 들어가는지 빠르기와 셈여림을 보고 확인하라고 알린다. 활이 짧아 활을 더 자주 바꾼다.
AI가 할 일: 이음줄을 나누는 안을 낸다. 몇 초까지라고 말하지 않는다
덧붙임: 빠르기에 달렸다는 말은 Stevens가 현악기 일반에 대해 한 것이다. 활이 짧아 한 활의 시간이 더 짧다는 말은 TOR의 것이다.
근거: DBS-I-046, DBS-I-045, DBS-I-044

## DBS-R-13 (하모닉스) advisory, both
규칙: 2~5번째 배음의 자연 하모닉스는 개방현보다 12, 19, 24, 28반음 높은 음이다. 인공 하모닉스는 짚은 음의 완전4도 위나 완전5도 위를 건드려 내며, 짚은 음보다 각각 24반음, 19반음 높은 음이 난다.
AI가 할 일: 자연 하모닉스로 낼 수 있는 음을 보여 준다.
덧붙임: 인공 하모닉스를 피하라는 문장(DBS-I-076)과 다섯째 배음보다 높은 배음(DBS-I-074)은 보류다.
근거: DBS-I-072, DBS-I-075

# 근거 주장
출처 표시는 단체(페이지)다.
### DBS-I-015 conditional | 저음 C 익스텐션을 달면 C1(24)까지 내려간다. 나는 음이다.
조건: ['저음 C 익스텐션이 있을 때만'] | 값: 24
- philharmonia (phil_bass): "The addition of a low C extension can take the lowest string down to C1." / 앞뒤: The bass sounds an octave lower than written, and its strings are tuned in fourths, sounding as follows: G2, D2, A1, E1. The addition of a low C extension can take the lowest string down to C1. Frequency Range
- stevens (st_03a): "(C0) E0-G3 (c3=mid)" / 앞뒤: 1. Clef, Range (C0) E0-G3 (c3=mid) (note adler uses c4=mid) 2.
- tor (tor_bass): "allowing for all chromatic pitches above low C." / 앞뒤: One unique aspect of the bass is that it often has a low C attachment, enabling the instrument to travel yet lower. By flipping a stopping apparatus by the nut, the length of the open string becomes longer, allowing for all chromatic pitches above low C. It cannot be expected that all players have t
### DBS-I-016 approved | 익스텐션은 전문 관현악단에 흔하지만 모든 연주자가 가지고 있다고 기대할 수는 없다.
조건: [] | 값: "모두 갖추지는 않음"
- tor (tor_bass): "It cannot be expected that all players have this, but in a college or professional orchestra, there are usually at least a few basses with this attachment." / 앞뒤: By flipping a stopping apparatus by the nut, the length of the open string becomes longer, allowing for all chromatic pitches above low C. It cannot be expected that all players have this, but in a college or professional orchestra, there are usually at least a few basses with this attachment. This 
- wikipedia (wiki_Double_bass): "Most professional orchestral players use four-string double basses with a C extension."
### DBS-I-003 conditional | 더블베이스는 적은 음보다 한 옥타브 낮게 난다.
조건: ['낮은음자리표의 관현악 기보일 때. 테너·높은음자리표에서는 악보마다 다를 수 있다(DBS-I-009)'] | 값: -12
- tor (tor_bass): "It sounds an octave lower than written." / 앞뒤: bass is the only transposing bowed string. It sounds an octave lower than written. bass is tuned in fourths, while the other strings are tuned in fifths.
- philharmonia (phil_bass): "The bass sounds an octave lower than written" / 앞뒤: Range The bass sounds an octave lower than written, and its strings are tuned in fourths, sounding as follows: G2, D2, A1, E1. The addition of a low C extension can take the lowest string down to C1.
- mymusictheory (mymt_std): "the only standard orchestral instrument which sounds an octave lower than written" / 앞뒤: French horn (the only standard orchestral instrument pitched in F) Double bass (the only standard orchestral instrument which sounds an octave lower than written) There are lots of other instruments of course, but these are the only ones you need to know about in your grade 4 exam!
### DBS-I-009 approved | 테너나 높은음자리표에서 한 옥타브 낮게 나는지는 악보마다 다를 수 있다. TOR은 어느 쪽인지 악보에 적으라고 권한다.
조건: [] | 값: "악보에 밝힌다"
- tor (tor_bass): "Because of this inconsistency, if you do use treble or tenor clef, make a note about whether those pitches will sound down an octave or not." / 앞뒤: In some scores, music using these clefs is not transposing, while bass clef notes are. Because of this inconsistency, if you do use treble or tenor clef, make a note about whether those pitches will sound down an octave or not. Notes, as well as positions, are further apart on bass than any other st
- wikipedia (wiki_Double_bass): "This transposition applies even when bass players are reading the tenor and treble clef"
- wikipedia (wiki_Double_bass): "Italian solo music is typically written at the sounding pitch"
### DBS-I-028 approved | Hugill은 합주에서 화음을 나누어(divisi) 맡긴다고 한다. TOR은 합주 악구에서 한 사람이 켜는 세 음과 네 음 화음을 피하라고 한다.
조건: [] | 값: "나누어 연주"
- philharmonia (hugm_chords): "where there is an orchestral section, these will be played divisi." / 앞뒤: Writing chords for the double bass is relatively rare and, where there is an orchestral section, these will be played divisi. The most familiar chords are octaves,
- tor (tor_bass): "Triple and quadruple stop should be avoided for ensemble passages, though they are possible for solo playing if a “crunchy” sound is desired." / 앞뒤: double stops that don’t incorporate at least one open string are tricky. Triple and quadruple stop should be avoided for ensemble passages, though they are possible for solo playing if a “crunchy” sound is desired. The bass , like viola, has a reputation for being simple and unadventuresome.
- tor (tor_string-basics): "If string multiple stops should not be divided, write non div" / 앞뒤: To cancel out divisi, the term unisono (unis.) must be written above the staff. If string multiple stops should not be divided, write non div (see Figure 1). View fullsize
### DBS-I-043 approved | 한 파트에 두 음을 적고 divisi라고 하면 연주자들이 나누어 맡는다.
조건: [] | 값: "divisi"
- philharmonia (hugm_chords): "where there is an orchestral section, these will be played divisi." / 앞뒤: Writing chords for the double bass is relatively rare and, where there is an orchestral section, these will be played divisi. The most familiar chords are octaves,
- tor (tor_string-basics): "the word divisi (div.) written above the staff indicates that half of the players should play the top, while the other half plays the bottom." / 앞뒤: The players of each string part share the same part, and usually perform the same notes and rhythms. If more than one note at a time is required, the word divisi (div.) written above the staff indicates that half of the players should play the top, while the other half plays the bottom. If the secti
### DBS-I-008 approved | 보통 낮은음자리표로 적고, 높은 음에는 테너나 높은음자리표를 쓰기도 한다.
조건: [] | 값: "낮은음자리표"
- tor (tor_bass): "Bass parts are normally written in bass clef. For higher figures, tenor or treble clef may be used." / 앞뒤: In chamber music, the bass is more likely to be left undoubled. Bass parts are normally written in bass clef. For higher figures, tenor or treble clef may be used. In some scores, music using these clefs is not transposing, while bass clef notes are.
- stevens (st_03a): "3. Reads in Bass clef" / 앞뒤: Fingering getting smaller 3. Reads in Bass clef. Also can read Tenor and Treble
### DBS-I-046 approved | 긴 이음줄이 한 활에 들어가는지는 셈여림에 달렸고, Stevens는 현악기 일반에 대해 빠르기도 든다. TOR은 첼로와 베이스가 활이 짧아 같은 셈여림에서 한 활의 시간이 더 짧다고 한다.
조건: [] | 값: "빠르기와 셈여림에 달림"
- tor (tor_right-hand-techniques): "This means they can play even fewer seconds per bow at a given dynamic level." / 앞뒤: Though cellos and basses are the largest string instruments, their bows are shorter than those used for other string instruments. This means they can play even fewer seconds per bow at a given dynamic level. Sometimes it is necessary to change bow directions during a sustained pitch.
- stevens (st_02a): "b. Limit to how many notes can be slurred (tempi, dynamic) c. Bass and Celli bows are shorter" / 앞뒤: Heavier at Frog (Au Talon), Lighter at Tip (Punto dArco) b. Limit to how many notes can be slurred (tempi, dynamic) c. Bass and Celli bows are shorter
### DBS-I-045 approved | 활이 짧아 악구 안에서 활을 더 자주 바꾼다.
조건: [] | 값: "더 자주 바꿈"
- tor (tor_bass): "requires more frequent bow changes." / 앞뒤: First to fourth fingers in one position span only a major second. bass has a shorter bow than violin and viola, and requires more frequent bow changes. bass has a quite dark timbre, much darker than violin, cello, or even viola.
- philharmonia (hugm_bowing): "so there tend to be more changes in bow direction during musical phrases." / 앞뒤: feature of bass bowing is that the bow is much shorter than other stringed instrument bows, so there tend to be more changes in bow direction during musical phrases. NAME
### DBS-I-044 approved | 활이 바이올린과 비올라의 활보다 짧다.
조건: [] | 값: "짧음"
- tor (tor_bass): "bass has a shorter bow than violin and viola, and requires more frequent bow changes." / 앞뒤: First to fourth fingers in one position span only a major second. bass has a shorter bow than violin and viola, and requires more frequent bow changes. bass has a quite dark timbre, much darker than violin, cello, or even viola.
- philharmonia (hugm_bowing): "the bow is much shorter than other stringed instrument bows" / 앞뒤: A general feature of bass bowing is that the bow is much shorter than other stringed instrument bows, so there tend to be more changes in bow direction during musical phrases.
- stevens (st_02a): "c. Bass and Celli bows are shorter" / 앞뒤: Limit to how many notes can be slurred (tempi, dynamic) c. Bass and Celli bows are shorter
### DBS-I-072 approved | 자연 하모닉스는 개방현의 마디를 가볍게 건드려 낸다. 줄의 1/2, 1/3, 1/4, 1/5 자리에서 개방현보다 12, 19, 24, 28반음 높은 음이 난다.
조건: [] | 값: {"partials": {"2": 12, "3": 19, "4": 24, "5": 28}}
- philharmonia (hugm_mute): "the string is lightly fingered at a nodal point to produce a "fluted" sound"
- philharmonia (hugm_mute): "1/2 (gives 8ve above open string) 1/3 (gives 8ve+5th above open string) 1/4 (gives 2x8ves above open string) 1/5 (gives 2x8ves+maj3rd above open string)" / 앞뒤: nodal points on a string are as follows: 1/2 (gives 8ve above open string) 1/3 (gives 8ve+5th above open string) 1/4 (gives 2x8ves above open string) 1/5 (gives 2x8ves+maj3rd above open string) Further
### DBS-I-075 approved | 인공 하모닉스는 짚은 음의 완전4도 위나 완전5도 위를 건드려 낸다. 짚은 음보다 각각 24반음, 19반음 높은 음이 난다.
조건: [] | 값: {"touch_semitones": {"5": 24, "7": 19}}
- philharmonia (hugm_mute): "the string is stopped normally, and then fingered (with the little finger) at a point a 4th or a 5th above the stopped note"
- philharmonia (hugm_mute): "the first will produce a note 2x8ves above the stopped note, the second an 8ve+5th above the stopped note." / 앞뒤: that in this case: the first will produce a note 2x8ves above the stopped note, the second an 8ve+5th above the stopped note. Often a small notehead in brackets is used to indicate

# 보류된 주장(규칙이 기대면 안 되는 것)
DBS-I-017: 익스텐션 음은 낮은 음을 괄호로, 한 옥타브 위 음을 보통 음표로 함께 적는다. 익스텐션이 없는 연주자는 한 옥타브 올려 낸다.
DBS-I-018: 5현은 줄을 하나 더한 악기로, 보통 낮은 줄을 더해 음역을 아래로 넓힌다. 드물게 높은 줄을 더하기도 한다.
DBS-I-019: 5현의 가장 낮은 줄은 B0(23)이 흔하고 C1(24)로도 맞춘다.
DBS-I-074: 베이스 문헌에는 열째 배음까지 나온다.
DBS-I-076: 관현악에서는 인공 하모닉스를 피한다. TOR은 독주 문헌에는 나온다고 한다.

# B. 악기 주장 셋
승인 기준: 비백과 단체 2곳 이상이 문장 전체를 직접 말해야 한다. 같은 단체의 두 페이지는 한 곳이다. 악기군 전체를 말하는 출처는 이 악기를 포함하고 이 악기의 예외가 없을 때 센다.
TOR의 string-basics는 이렇게 적는다: "The bowed string family of the modern symphony orchestra consists of only four instruments: violin, viola, cello, and bass."
### VLN-I-051 | 손가락 트레몰로는 두 음을 트릴처럼 빠르게 번갈아 내는 연주법이며, 온음보다 넓은 음정도 쓸 수 있다.
대상: 현대 표준 어쿠스틱 바이올린
- philharmonia (vn_hug_m_lefthand): "a trill between two notes more than a tone apart."
- tor (vn_tor_alternative-timbres): "Fingered tremolos quickly oscillate between two pitches, resembling trills. While trills are always a half- or whole-step apart, fingered tremolos may alternate between larger intervals." / 앞뒤: On strings, there are two types of tremolo: fingered and bowed. Fingered tremolos quickly oscillate between two pitches, resembling trills. While trills are always a half- or whole-step apart, fingered tremolos may alternate between larger intervals. Though tremolos rocking between two adjacent stri
### VLA-I-033 | 레가토는 이음줄 안의 음들을 매끄럽게 잇는 연주법이다.
대상: 현대 표준 어쿠스틱 비올라
- philharmonia (va_hug_bowing): "slurred notes played in a single bow, without breaks."
- tor (vn_tor_right-hand-techniques): "Slurred passages without any additional articulations are played as smoothly as possible." / 앞뒤: Legato Techniques. Slurred passages without any additional articulations are played as smoothly as possible. Performers often play détaché passages slightly detached as, indeed, the name implies.
### VCL-I-039 | 레가토는 이음줄 안의 음들을 매끄럽게 잇는 연주법이다.
대상: 현대 표준 어쿠스틱 첼로
- philharmonia (vc_hug_bowing): "slurred notes played in a single bow, without breaks."
- tor (vn_tor_right-hand-techniques): "Slurred passages without any additional articulations are played as smoothly as possible." / 앞뒤: Legato Techniques. Slurred passages without any additional articulations are played as smoothly as possible. Performers often play détaché passages slightly detached as, indeed, the name implies.
