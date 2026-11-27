#!/usr/bin/env bash
# STEP 0 시험용 실제 SFZ 음원(VSCO 2 CE 하프·키스위치 플루트, CC0)을 저장소 밖에 받는다.
# 전체 저장소(수 GB)를 받지 않고 필요한 SFZ와 참조 WAV만 받는다. 기존 파일은 덮어쓰지 않는다.
# 필요 호스트: github.com (git). 대상: ${FC_STEP0_SAMPLES:-$HOME/step0-samples}/vsco2ce
set -euo pipefail
DEST="${FC_STEP0_SAMPLES:-$HOME/step0-samples}/vsco2ce"
COMMIT=6dd651d55dde97fd4028699be9d4481f26917891   # VSCO-2-CE 'SFZ' 브랜치, 확인일 2026-11-27
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

if [ -e "$DEST/Harp.sfz" ]; then
  echo "이미 있음: $DEST (덮어쓰지 않음)"; exit 0
fi
git clone --filter=blob:none --no-checkout --depth 1 -b SFZ https://github.com/sgossner/VSCO-2-CE.git "$WORK/repo"
cd "$WORK/repo"
test "$(git rev-parse HEAD)" = "$COMMIT" || echo "경고: SFZ 브랜치가 확인한 커밋과 다릅니다 ($(git rev-parse HEAD))"
git -c gc.auto=0 checkout HEAD -- Harp.sfz Flute-KS.sfz FluteSusVib.sfz LICENSE Readme.txt
# SFZ가 참조하는 샘플 경로만 골라 받는다(default_path의 역슬래시 처리 포함)
git ls-tree -r --name-only HEAD > "$WORK/names.txt"
python3 - "$WORK/names.txt" Harp.sfz Flute-KS.sfz > "$WORK/need.txt" <<'EOF'
import re, sys
names = open(sys.argv[1]).read().splitlines()
lower = {n.lower(): n for n in names}
for sfz in sys.argv[2:]:
    txt = re.sub(r"//.*", "", open(sfz, encoding="latin-1").read())
    dp = ""
    for k, v in re.findall(r"(default_path|sample)=([^\n\r]+?)(?=\s+[a-z_0-9]+=|\s*<|\s*$)", txt, re.M):
        v = v.strip().replace("\\", "/")
        if k == "default_path":
            dp = v
            continue
        n = lower.get((dp + v).lower())
        if n:
            print(n)
        else:
            print("누락: " + dp + v, file=sys.stderr)
EOF
sort -u "$WORK/need.txt" | tr '\n' '\0' | xargs -0 git -c gc.auto=0 checkout HEAD --
mkdir -p "$DEST"
cp -r Harp.sfz Flute-KS.sfz FluteSusVib.sfz LICENSE Readme.txt Strings Woodwinds "$DEST/"
echo "완료: $DEST ($(find "$DEST" -name '*.wav' | wc -l) WAV)"
