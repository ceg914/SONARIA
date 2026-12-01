"""S1-06 저장·복구: 왕복, 실패 주입, 손상, manifest 손상, 강제 종료, 자동 저장 복구, 잠금, 사본, 마이그레이션, 누락 리소스, 쓰기 오류."""
from __future__ import annotations

import json
import os
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
from .s1util import ROOT, record

from sonaria.commands.edits import DeleteNotes, MoveNotes
from sonaria.core.errors import ProjectLocked, SchemaTooNew, StorageError
from sonaria.model.entities import Asset, Instrument
from sonaria.model.factory import sample_project
from sonaria.storage.lock import LOCK_NAME
from sonaria.storage.session import ProjectSession
from sonaria.storage.store import INJECTION_POINTS, MANIFEST, FailureInjection


def _new(tmp_path, name="시험"):
    return ProjectSession.create(tmp_path, name, doc=sample_project(name))


def _edit(s, k=1):
    ids = sorted(i for i, n in s.doc.notes.items() if not n.protected)
    s.history.execute(MoveNotes(ids[k:k + 3], 240, 1))


def test_s1_06a_roundtrip(tmp_path):
    s = _new(tmp_path)
    _edit(s)
    h = s.doc.state_hash()
    s.save()
    s.close()
    r = ProjectSession.open(s.root)
    ok = r.session.doc.state_hash() == h and not r.session.history.is_modified
    r.session.close()
    record("S1-06a", "PASS" if ok else "FAIL", {"revision": r.report.loaded_revision})
    assert ok


def test_s1_06b_failure_injection(tmp_path):
    res = {}
    for point in INJECTION_POINTS:
        s = _new(tmp_path / point)
        saved_hash = s.doc.state_hash()
        _edit(s, 2)
        s.store.fail_at = point
        try:
            s.save()
            res[point] = "no_failure"
            continue
        except FailureInjection:
            pass
        s.close()
        r = ProjectSession.open(s.root)
        loaded = r.session.doc.state_hash()
        leftovers = [p.name for p in (s.root / "revisions").glob(".tmp-*")] + [p.name for p in s.root.glob(f".{MANIFEST}.*.tmp")]
        r.session.close()
        # before_prune: 새 세대가 이미 커밋된 뒤라 새 상태가 열려야 한다. 그 밖은 직전 저장본.
        expect_new = point == "before_prune"
        good = (loaded != saved_hash) if expect_new else (loaded == saved_hash)
        res[point] = {"opened_expected_state": good, "expected": "new" if expect_new else "previous",
                      "temp_left_after_open": leftovers}
    ok = all(isinstance(v, dict) and v["opened_expected_state"] and not v["temp_left_after_open"] for v in res.values())
    record("S1-06b", "PASS" if ok else "FAIL", {"points": res})
    assert ok, res


def test_s1_06c_corrupt_revision_falls_back(tmp_path):
    s = _new(tmp_path)
    h1 = s.doc.state_hash()
    _edit(s)
    s.save()
    cur = s.current_revision
    s.close()
    f = s.root / "revisions" / cur / "composition.json"
    raw = bytearray(f.read_bytes())
    raw[len(raw) // 2] ^= 0x20
    f.write_bytes(bytes(raw))
    r = ProjectSession.open(s.root)
    ok = (r.session.doc.state_hash() == h1 and r.report.skipped and r.report.skipped[0]["revision"] == cur
          and any(p.name.startswith(f"corrupt-{cur}") for p in (s.root / "recovery").iterdir()) and f.exists())
    rep = {"skipped": r.report.skipped, "loaded": r.report.loaded_revision, "modified_after_recovery": r.session.history.is_modified}
    r.session.close()
    record("S1-06c", "PASS" if ok else "FAIL", rep)
    assert ok


def test_s1_06d_corrupt_manifest(tmp_path):
    s = _new(tmp_path)
    _edit(s)
    s.save()
    h = s.doc.state_hash()
    s.close()
    (s.root / MANIFEST).write_text("{ 깨진 내용", encoding="utf-8")
    r = ProjectSession.open(s.root)
    ok = r.session.doc.state_hash() == h and r.report.manifest_recovered
    r.session.save("repair")  # 다시 저장하면 manifest가 복구된다
    r.session.close()
    repaired = json.loads((s.root / MANIFEST).read_text(encoding="utf-8"))["current_revision"]
    record("S1-06d", "PASS" if ok else "FAIL", {"manifest_recovered": r.report.manifest_recovered, "repaired_to": repaired})
    assert ok


@pytest.mark.slow
def test_s1_06e_forced_kill(tmp_path):
    s = _new(tmp_path)
    initial = s.doc.state_hash()
    root = s.root
    s.close()
    rng = random.Random(42)
    trials, ok_count, details = 30, 0, []
    for i in range(trials):
        p = subprocess.Popen([sys.executable, str(Path(__file__).with_name("_save_loop.py")), str(root), str(i)],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        hashes = {initial} | {d["hash"] for d in details if "hash" in d}
        assert p.stdout.readline().strip() == "READY"
        deadline = time.monotonic() + rng.uniform(0.05, 0.6)
        seen = 0
        while time.monotonic() < deadline:
            line = p.stdout.readline()
            if line.startswith("STATE"):
                hashes.add(line.split()[1])
                seen += 1
        p.kill()
        rest = p.stdout.read() or ""
        for line in rest.splitlines():
            if line.startswith("STATE"):
                hashes.add(line.split()[1])
        p.wait()
        try:
            r = ProjectSession.open(root, verify_resources=False)
            h = r.session.doc.state_hash()
            good = h in hashes
            r.session.close()
            details.append({"trial": i, "states_seen": seen, "opened": True, "known_state": good, "crash_lock": r.crash_detected,
                            "hash": h})
            ok_count += good
        except Exception as e:  # noqa: BLE001
            details.append({"trial": i, "opened": False, "error": type(e).__name__})
        initial = details[-1].get("hash", initial)
    ok = ok_count == trials
    record("S1-06e", "PASS" if ok else "FAIL", {"trials": trials, "ok": ok_count,
                                                 "details": [{k: v for k, v in d.items() if k != "hash"} for d in details]})
    assert ok


def test_s1_06f_autosave_and_crash_recovery(tmp_path):
    s = _new(tmp_path)
    root = s.root
    saved = s.doc.state_hash()
    cur_rev = s.current_revision
    _edit(s, 3)
    snap = s.doc.snapshot()
    s.autosave_snapshot(snap)
    auto_hash = s.doc.state_hash()
    main_unchanged = json.loads((root / MANIFEST).read_text(encoding="utf-8"))["current_revision"] == cur_rev
    # 비정상 종료 흉내: 잠금을 놓지 않고, 잠금의 PID를 죽은 프로세스로 바꾼다
    lock = json.loads((root / LOCK_NAME).read_text(encoding="utf-8"))
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    lock["pid"] = dead.pid
    lock["session"] = "crashed-session"
    (root / LOCK_NAME).write_text(json.dumps(lock), encoding="utf-8")
    r = ProjectSession.open(root)
    crash, avail = r.crash_detected, r.autosave_available is not None
    opened_saved = r.session.doc.state_hash() == saved
    r.session.restore_autosave()
    restored = r.session.doc.state_hash() == auto_hash and r.session.history.is_modified
    r.session.close()
    ok = main_unchanged and crash and avail and opened_saved and restored
    record("S1-06f", "PASS" if ok else "FAIL", {"autosave_did_not_touch_main": main_unchanged, "crash_detected": crash,
                                                "autosave_offered": avail, "restored_equals_autosave": restored})
    assert ok


def test_s1_06g_locks(tmp_path):
    s = _new(tmp_path)
    root = s.root
    res = {}
    # 1) 같은 컴퓨터의 살아 있는 다른 프로세스
    holder = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    lock = json.loads((root / LOCK_NAME).read_text(encoding="utf-8"))
    s.lock.held = False  # 이 세션의 잠금을 다른 프로세스 것으로 바꾼다
    lock.update(pid=holder.pid, session="other")
    (root / LOCK_NAME).write_text(json.dumps(lock), encoding="utf-8")
    try:
        ProjectSession.open(root)
        res["live_pid_refused"] = False
    except ProjectLocked as e:
        res["live_pid_refused"] = e.code == "error.lock.same_host"
    holder.kill()
    holder.wait()
    # 2) 죽은 PID → 인수
    r = ProjectSession.open(root)
    res["dead_pid_taken_over"] = r.crash_detected
    r.session.close()
    # 3) 다른 컴퓨터 → 거부, force면 인수
    lock.update(host="other-machine", pid=1, session="x")
    (root / LOCK_NAME).write_text(json.dumps(lock), encoding="utf-8")
    try:
        ProjectSession.open(root)
        res["other_host_refused"] = False
    except ProjectLocked as e:
        res["other_host_refused"] = e.code == "error.lock.other_host"
    r = ProjectSession.open(root, force=True)
    r.session.close()
    res["force_open"] = True
    # 4) 복사한 프로젝트(잠금 경로가 다름) → 열림
    r = ProjectSession.open(root)  # 잠금을 잡은 채로
    copy = tmp_path / "copy"
    shutil.copytree(root, copy)
    r2 = ProjectSession.open(copy)
    res["copy_opens"] = True
    res["copy_path_changed_flag"] = r2.path_changed
    r2.session.close()
    r.session.close()
    ok = all(res.values())
    record("S1-06g", "PASS" if ok else "FAIL", res)
    assert ok, res


def test_s1_06h_save_as(tmp_path):
    s = _new(tmp_path)
    _edit(s)
    s.save()
    orig_files = {p.relative_to(s.root).as_posix(): p.read_bytes() for p in s.root.rglob("*") if p.is_file() and p.name != LOCK_NAME}
    orig_ids = (set(s.doc.notes), set(s.doc.tracks), set(s.doc.clips))
    s.autosave_snapshot(s.doc.snapshot())
    new = s.save_as(tmp_path / "out", "사본")
    s.close()
    after = {p.relative_to(s.root).as_posix(): p.read_bytes() for p in s.root.rglob("*") if p.is_file() and p.name != LOCK_NAME}
    autosave_existing = {k for k in after if k.startswith("autosave/")}
    res = {
        "new_project_id": new.doc.info.id != s.doc.info.id,
        "copied_from": new.doc.info.copied_from == s.doc.info.id,
        "entity_ids_kept": (set(new.doc.notes), set(new.doc.tracks), set(new.doc.clips)) == orig_ids,
        "no_autosave_copied": not (new.root / "autosave" / "latest.json").exists(),
        "lock_is_new_session": json.loads((new.root / LOCK_NAME).read_text(encoding="utf-8"))["path"] == str(new.root),
        "original_untouched": {k: v for k, v in after.items() if k not in autosave_existing} == orig_files,
        "single_revision": len(list((new.root / "revisions").iterdir())) == 1,
    }
    new.close()
    ok = all(res.values())
    record("S1-06h", "PASS" if ok else "FAIL", res)
    assert ok, res


def _make_v0(root: Path) -> None:
    """STEP 0 저장 PoC 형식 프로젝트를 만든다(PoC 코드 그대로 사용)."""
    sys.path.insert(0, str(ROOT / "prototypes" / "step0" / "python"))
    import project_store as P

    st = P.ProjectStore(root)
    st.acquire_lock()
    st.save(P.sample_project(), "step0")
    st.release_lock()


def test_s1_06i_migration(tmp_path):
    root = tmp_path / "legacy"
    _make_v0(root)
    before = {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    r = ProjectSession.open(root)
    s = r.session
    mig = r.report.migrated
    after_open = {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file() and p.name != LOCK_NAME}
    res = {"migrated": mig is not None, "clips_created": (mig or {}).get("clips_created"),
           "notes": len(s.doc.notes), "expressions": len(s.doc.expressions), "modified_flag": s.history.is_modified,
           "original_unchanged_after_open": after_open == before,
           "ai_dropped_reported": bool((mig or {}).get("dropped"))}
    s.save("migrated")
    s.close()
    r2 = ProjectSession.open(root)
    res["reopen_v1"] = r2.report.migrated is None and len(r2.session.doc.notes) == res["notes"]
    res["legacy_manifest_kept"] = (root / "project.json").read_bytes() == before["project.json"]
    r2.session.close()
    # 더 새로운 스키마는 거부
    man = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    man["schema_version"] = 99
    (root / MANIFEST).write_text(json.dumps(man), encoding="utf-8")
    try:
        ProjectSession.open(root)
        res["too_new_refused"] = False
    except SchemaTooNew as e:
        res["too_new_refused"] = "v99" in e.message
    ok = (res["migrated"] and res["notes"] == 12 and res["expressions"] == 1 and res["original_unchanged_after_open"]
          and res["reopen_v1"] and res["too_new_refused"] and res["modified_flag"] and res["legacy_manifest_kept"])
    record("S1-06i", "PASS" if ok else "FAIL", res)
    assert ok, res


def test_s1_06j_missing_resources(tmp_path):
    d = sample_project()
    from sonaria.storage.session import ProjectSession as PS

    (tmp_path / "res").mkdir()
    real = tmp_path / "res" / "ok.sf2"
    real.write_bytes(b"x" * 100)
    import hashlib

    good_hash = hashlib.sha256(real.read_bytes()).hexdigest()
    d.instruments["i-ok"] = Instrument(id="i-ok", name="있음", engine="fluidsynth", source=str(real), sha256=good_hash)
    d.instruments["i-gone"] = Instrument(id="i-gone", name="없음", engine="sfizz", source="nowhere/gone.sfz")
    d.instruments["i-changed"] = Instrument(id="i-changed", name="바뀜", engine="fluidsynth", source=str(real), sha256="0" * 64)
    s = PS.create(tmp_path, "자원", doc=d)
    (s.root / "assets" / "a.wav").write_bytes(b"RIFF....")
    d.assets["a-ok"] = Asset(id="a-ok", path="assets/a.wav", sha256=hashlib.sha256(b"RIFF....").hexdigest(), size=8)
    d.assets["a-gone"] = Asset(id="a-gone", path="assets/none.wav", sha256="1" * 64, size=3)
    d.assets["a-bad"] = Asset(id="a-bad", path="assets/a.wav", sha256="2" * 64, size=8)
    d.assets["a-out"] = Asset(id="a-out", path="../outside.wav", sha256="3" * 64, size=1)
    s.save()
    s.close()
    r = PS.open(s.root)
    got = sorted((m.kind, m.id, m.reason) for m in r.missing)
    r.session.close()
    expect = sorted([("instrument", "i-gone", "missing"), ("instrument", "i-changed", "hash_mismatch"),
                     ("asset", "a-gone", "missing"), ("asset", "a-bad", "hash_mismatch"), ("asset", "a-out", "outside_project")])
    ok = got == expect
    record("S1-06j", "PASS" if ok else "FAIL", {"reported": got, "expected": expect})
    assert ok


def test_s1_06k_write_errors(tmp_path):
    res = {}
    for kind, exc in (("disk_full", OSError(28, "No space left on device")), ("permission", PermissionError(13, "denied"))):
        s = _new(tmp_path / kind)
        prev = s.doc.state_hash()
        rev = s.current_revision
        _edit(s)
        calls = {"n": 0}

        def hook(path, data, exc=exc):
            calls["n"] += 1
            if calls["n"] == 3:
                raise exc

        s.store.write_hook = hook
        try:
            s.save()
            res[kind] = "no_error"
            continue
        except OSError:
            pass
        still_modified = s.history.is_modified
        s.store.write_hook = None
        s.close()
        r = ProjectSession.open(s.root)
        res[kind] = {"error_raised": True, "still_unsaved": still_modified, "previous_intact": r.session.doc.state_hash() == prev,
                     "revision_same": r.report.loaded_revision == rev}
        r.session.close()
    ok = all(isinstance(v, dict) and all(v.values()) for v in res.values())
    record("S1-06k", "PASS" if ok else "FAIL", res)
    assert ok, res
