"""S1-06e 보조: 프로젝트를 편집·저장하는 일을 끝없이 반복한다. 부모 시험이 무작위 시점에 이 프로세스를 죽인다.
저장을 시작하기 전에 그 상태의 해시를 표준 출력에 적는다(부모가 '저장했을 수 있는 상태' 집합을 만든다)."""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from sonaria.commands.edits import MoveNotes  # noqa: E402
from sonaria.storage.session import ProjectSession  # noqa: E402

root = Path(sys.argv[1])
seed = int(sys.argv[2])
rng = random.Random(seed)
r = ProjectSession.open(root, verify_resources=False)
s = r.session
ids = sorted(i for i, n in s.doc.notes.items() if not n.protected)
print("READY", flush=True)
while True:
    nid = rng.choice(ids)
    try:
        s.history.execute(MoveNotes([nid], 0, rng.choice([-1, 1])))
    except Exception:  # noqa: BLE001 - 범위를 벗어나면 다른 음표로
        continue
    print("STATE", s.doc.state_hash(), flush=True)
    s.save("loop")
