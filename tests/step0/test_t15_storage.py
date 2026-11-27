"""T15: 저장 round-trip, 실패 주입 후 마지막 유효 세대 복구, 사본 잠금, 스키마 마이그레이션."""
import json
import shutil
import subprocess
import sys

import pytest
from pydantic import ValidationError

import step0_common as C
from project_store import (FailureInjection, Project, ProjectLocked, ProjectStore, migrate, sample_project)


def test_t15_storage(tmp_path):
    res = {}
    root = tmp_path / "workspace" / "projects" / "fixture-ost-forest"
    st = ProjectStore(root)
    st.acquire_lock()
    p1 = sample_project()
    r1 = st.save(p1, "첫 저장")
    loaded, rep = ProjectStore(root, session=st.session).load()
    res["roundtrip_equal"] = loaded == p1
    res["roundtrip_report"] = rep

    # 두 번째 세대
    p2 = p1.model_copy(deep=True)
    p2.notes[0].velocity = 99
    p2.master_gain_db = -2.0
    r2 = st.save(p2, "둘째 저장")
    res["second_equal"] = ProjectStore(root, session=st.session).load()[0] == p2

    # 실패 주입: 각 지점에서 중단해도 직전 유효 세대(p2)로 열려야 한다
    inj = {}
    for point in ("after_first_part", "before_revision_rename", "before_manifest_replace", "before_manifest_rename"):
        p3 = p2.model_copy(deep=True)
        p3.name = f"중단-{point}"
        st.fail_at = point
        with pytest.raises(FailureInjection):
            st.save(p3)
        st.fail_at = None
        got, rep = ProjectStore(root, session=st.session).load()
        leftovers = ProjectStore(root, session=st.session).cleanup_temp()
        inj[point] = {"loaded_previous": got == p2, "loaded_revision": rep["loaded"], "temp_cleaned": leftovers}
    res["failure_injection"] = inj

    # 손상: 현재 세대 파일을 잘라냄 → 이전 세대로 복구 + recovery/ 격리 사본
    r3 = st.save(p2.model_copy(update={"name": "손상될 세대"}), "셋째")
    comp = root / "revisions" / r3 / "composition.json"
    comp.write_bytes(comp.read_bytes()[: len(comp.read_bytes()) // 2])
    got, rep = ProjectStore(root, session=st.session).load()
    res["corruption"] = {"fell_back_to": rep["loaded"], "expected": r2, "equal_previous": got == p2,
                         "skipped": rep["skipped"], "quarantined": (root / "recovery" / f"corrupt-{r3}").exists(),
                         "corrupt_original_kept": comp.exists()}

    # 잠금: 같은 경로·다른 세션 → 거부, 복사본(잠금 파일 포함) → 허용, 죽은 PID → 인수
    locks = {}
    try:
        ProjectStore(root).acquire_lock()
        locks["same_path_other_session"] = "허용됨(실패)"
    except ProjectLocked as e:
        locks["same_path_other_session"] = f"거부: {e}"
    copy = tmp_path / "복사본" / "fixture-ost-forest"
    shutil.copytree(root, copy)
    locks["copied_lock_file_present"] = (copy / "project.lock").exists()
    c = ProjectStore(copy)
    c.acquire_lock()
    locks["copy_opened"] = c.load()[0] == p2
    dead = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"], capture_output=True, text=True)
    lk = json.loads((root / "project.lock").read_text(encoding="utf-8"))
    lk.update({"pid": int(dead.stdout), "session": "dead-session"})
    (root / "project.lock").write_text(json.dumps(lk), encoding="utf-8")
    s2 = ProjectStore(root)
    s2.acquire_lock()
    locks["stale_lock_taken_over"] = json.loads((root / "project.lock").read_text(encoding="utf-8"))["session"] == s2.session
    s2.release_lock()
    locks["released"] = not (root / "project.lock").exists()
    res["locks"] = locks

    # 마이그레이션 계획
    v0 = {"schema_version": 0, "id": "old", "name": "옛 프로젝트", "bpm": 100.0,
          "tracks": [{"id": "t", "name": "피아노", "kind": "instrument"}],
          "notes": [{"id": "a", "track_id": "t", "pitch": 60, "start_tick": 0, "length_tick": 960, "velocity": 80}]}
    mig = Project.model_validate(migrate(v0))
    res["migration_v0_to_v1"] = mig.tempo_map[0].bpm == 100.0
    try:
        migrate({"schema_version": 2})
        res["newer_schema_rejected"] = False
    except ValueError:
        res["newer_schema_rejected"] = True

    # 값 검증
    bad = {}
    for label, mutate in {"pitch_128": lambda d: d["notes"][0].update(pitch=128),
                          "length_0": lambda d: d["notes"][0].update(length_tick=0),
                          "nan_gain": lambda d: d.update(master_gain_db=float("nan")),
                          "dangling_track": lambda d: d["notes"][0].update(track_id="없음"),
                          "duplicate_note_id": lambda d: d["notes"][1].update(id=d["notes"][0]["id"])}.items():
        d = p2.model_dump()
        mutate(d)
        try:
            Project.model_validate(d)
            bad[label] = "통과(실패)"
        except ValidationError:
            bad[label] = "거부"
    res["validation"] = bad

    ok = (res["roundtrip_equal"] and res["second_equal"] and all(v["loaded_previous"] for v in inj.values())
          and res["corruption"]["equal_previous"] and res["corruption"]["fell_back_to"] == r2
          and locks["same_path_other_session"].startswith("거부") and locks["copy_opened"]
          and locks["stale_lock_taken_over"] and res["migration_v0_to_v1"] and res["newer_schema_rejected"]
          and all(v == "거부" for v in bad.values()))
    C.record("T15", "PASS" if ok else "FAIL", {"results": res, "revisions": [r1, r2, r3],
                                               "scope": "Linux ext4/overlay 파일 시스템. Windows NTFS의 os.replace·잠금은 미검증",
                                               "command": "pytest tests/step0/test_t15_storage.py"})
    assert ok, res
