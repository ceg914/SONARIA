# 더블베이스 음원 측정. 두 줄로 나누어 차례로 돌린다. 시간 시험(ex)은 맨 끝에 혼자 돌린다.
cd /home/user/SONARIA; T=docs/ike/tools; O=build/ike_bass/patch; V=/home/user/samples/vsco2ce; S=build/ike_bass/sso
N="Sonatina Symphonic Orchestra(커밋 825e240)의 패치를 ike_flatten_sfz.py로 푼 사본. 패치 해시는 사본의 것이다"
q1(){ python3 $T/ike_patch_probe.py $V/Contrabass-KS.sfz --date 2026-12-26 --out $O/vsco_ks.json; }
q2(){
for n in BassSoloSustain BassSoloPizzicato BassesSustain BassesPizzicato BassesTremolo; do python3 $T/ike_patch_probe.py $S/$n/$n.sfz --date 2026-12-26 --note "$N" --out $O/$n.json; done; }
q3(){
for p in SusVB SusNV Trem; do python3 $T/ike_brass_probe.py $V/Contrabass$p.sfz --inst double_bass --name vsco_$p --out $O/bp_$p.json; done
for p in Spic Pizz; do python3 $T/ike_brass_probe.py $V/Contrabass$p.sfz --inst double_bass --name vsco_$p --short --out $O/bp_$p.json; done
for f in FluidR3_GM TimGM6mb; do python3 $T/ike_brass_probe.py /usr/share/sounds/sf2/$f.sf2 --inst double_bass --name gm_$f --program 43 --out $O/bp_$f.json; python3 -I $T/ike_sf2_info.py /usr/share/sounds/sf2/$f.sf2 --program 43 --out $O/info_$f.json; done
for n in BassSoloSustain BassesSustain BassesTremolo; do python3 $T/ike_brass_probe.py $S/$n/$n.sfz --inst double_bass --name $n --out $O/bp_$n.json; done
for p in Spic Pizz; do python3 $T/ike_variant_gap.py $V/Contrabass$p.sfz --out $O/gap_$p.json; done
for p in SusVB SusNV; do python3 $T/ike_vibrato.py $V/Contrabass$p.sfz --out $O/vib_$p.json; done
for p in SusVB SusNV Trem Spic Pizz; do python3 $T/ike_pitch_recordings.py $V/Contrabass$p.sfz --out $O/rec_$p.json; done
python3 $T/ike_octave_check.py $O/octave.json $V/Contrabass{SusVB,SusNV,Trem,Spic,Pizz}.sfz $S/*/*.sfz; }
$1 > build/ike_bass/$1.log 2>&1; echo "끝 $?" >> build/ike_bass/$1.log
