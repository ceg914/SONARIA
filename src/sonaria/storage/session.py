"""열린 프로젝트 하나의 수명: 만들기·열기·저장·다른 이름으로 저장·자동 저장·비정상 종료 복구·닫기.

Qt와 무관하다. GUI는 스냅샷을 GUI 스레드에서 뜨고(빠름), 직렬화·쓰기는 작업 관리자 스레드에서 `save_snapshot`으로 한다.
"""
from __future__ import annotations

import logging
import re
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..commands.base import CommandHistory
from ..commands.shared import SetVersions
from ..core.errors import SonariaError, StorageError
from ..model.document import ProjectDocument, Snapshot, new_document
from ..model.entities import Branch, new_id
from .edit_log import EditLog
from .lock import ProjectLock
from .migrations import is_legacy_v0, migrate_v0
from .resources import MissingResource, check_resources
from .store import MANIFEST, OpenReport, ProjectStore

log = logging.getLogger("sonaria.session")

_BAD_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def safe_dir_name(name: str) -> str:
    s = _BAD_NAME.sub("_", name).strip().strip(".")
    return s[:80] or "project"


@dataclass
class OpenResult:
    session: "ProjectSession"
    report: OpenReport
    crash_detected: bool = False          # 죽은 PID의 잠금이 남아 있었음
    autosave_available: dict | None = None  # 복구할 수 있는 자동 저장(본 세대보다 새로움)
    path_changed: bool = False            # 다른 경로에 저장됐던 프로젝트(복사·이동)
    missing: list[MissingResource] = field(default_factory=list)


class ProjectSession:
    def __init__(self, root: Path, doc: ProjectDocument, store: ProjectStore, lock: ProjectLock, undo_limit: int = 1000):
        self.root = Path(root).resolve()
        self.doc = doc
        self.store = store
        self.lock = lock
        self.history = CommandHistory(doc, limit=undo_limit)
        self.current_revision: str | None = None
        self.last_saved_at: float | None = None
        self.last_autosave_at: float | None = None
        self.last_autosave_version: int = -1
        self.edit_log = EditLog(self.root / "ai_history" / "edits.jsonl")

    # ---- 만들기·열기
    @classmethod
    def create(cls, parent_dir: Path, name: str, *, revisions_keep: int = 10, undo_limit: int = 1000,
               doc: ProjectDocument | None = None) -> "ProjectSession":
        root = Path(parent_dir) / safe_dir_name(name)
        if root.exists() and any(root.iterdir()):
            raise StorageError("error.storage.dir_not_empty", path=str(root))
        doc = doc or new_document(name)
        store = ProjectStore(root, revisions_keep)
        store.init_dirs()
        lock = ProjectLock(root)
        lock.acquire()
        s = cls(root, doc, store, lock, undo_limit)
        s.save("create")
        return s

    @classmethod
    def open(cls, root: Path, *, force: bool = False, revisions_keep: int = 10, undo_limit: int = 1000,
             verify_resources: bool = True, yield_fn=None) -> OpenResult:
        root = Path(root)
        if root.is_file():  # project.sonaria 파일을 골랐을 때
            root = root.parent
        root = root.resolve()
        store = ProjectStore(root, revisions_keep)
        lock = ProjectLock(root)
        if not store.manifest_path.exists() and is_legacy_v0(root):
            lres = lock.acquire(force=force)
            try:
                doc, mig = migrate_v0(root)
            except BaseException:
                lock.release()
                raise
            s = cls(root, doc, store, lock, undo_limit)
            s.history.mark_unsaved()  # 변환 결과는 아직 v1으로 저장되지 않았다
            rep = OpenReport(migrated=mig)
            return OpenResult(s, rep, crash_detected=False, missing=check_resources(doc, root, verify_resources))
        if not store.manifest_path.exists() and not (root / "revisions").is_dir():
            raise StorageError("error.storage.not_project", path=str(root))
        lres = lock.acquire(force=force)
        try:
            doc, meta, report = store.load(yield_fn)
        except BaseException:
            lock.release()
            raise
        s = cls(root, doc, store, lock, undo_limit)
        s.current_revision = report.loaded_revision
        s.last_saved_at = meta.get("saved_at")
        if report.loaded_revision != report.requested_revision or report.manifest_recovered:
            s.history.mark_unsaved()  # 복구한 세대를 다시 저장해 manifest를 바로잡게 한다
        res = OpenResult(s, report, crash_detected=lres.stale_taken_over)
        try:
            man = store.read_manifest()
            res.path_changed = bool(man and man.get("last_saved_path") and man["last_saved_path"] != str(root))
        except (ValueError, OSError):
            pass
        if res.path_changed or lres.copied_lock_ignored:
            res.path_changed = True
        ptr = store.read_autosave_pointer()
        if ptr and ptr.get("saved_at", 0) > (s.last_saved_at or 0):
            res.autosave_available = ptr
        res.missing = check_resources(doc, root, verify_resources)
        return res

    def restore_autosave(self) -> dict:
        """자동 저장본으로 문서를 바꾼다. 실행 취소 기록은 비우고 '저장 안 됨' 상태가 된다."""
        loaded = self.store.load_autosave()
        if loaded is None:
            raise StorageError("error.storage.no_autosave")
        doc, ptr = loaded
        self.doc = doc
        self.history = CommandHistory(doc, limit=self.history.limit)
        self.history.mark_unsaved()
        self.history.note("restore", "history.autosave")   # 자동 저장본까지의 편집 내역은 남아 있지 않다
        return ptr

    # ---- 저장
    def snapshot(self) -> tuple[Snapshot, int]:
        """GUI 스레드에서 호출: 스냅샷과 그때의 실행 취소 위치."""
        return self.doc.snapshot(), self.history._top_token()

    def save_snapshot(self, snap: Snapshot, token: int, message: str = "", yield_fn=None) -> str:
        """작업 스레드에서 호출 가능. 성공하면 저장 시점 표시를 그 스냅샷 위치로 옮긴다."""
        parts = snap.to_parts(yield_fn)
        protect = {b.base_revision for b in snap.extensions.branches if b.base_revision} | {
            b.parent_revision for b in snap.extensions.branches if b.parent_revision}
        rev = self.store.save(parts, {"id": snap.info.id, "name": snap.info.name}, message, protect)
        self.current_revision = rev
        self.last_saved_at = time.time()
        self.history._saved_token = token
        self.edit_log.flush(self.history, snap.version, rev)
        try:
            self.store.clear_autosave()
        except OSError:
            pass
        return rev

    def save(self, message: str = "") -> str:
        snap, token = self.snapshot()
        return self.save_snapshot(snap, token, message)

    def autosave_snapshot(self, snap: Snapshot, yield_fn=None) -> str:
        parts = snap.to_parts(yield_fn)
        rev = self.store.write_autosave(parts, self.current_revision, snap.version)
        self.last_autosave_at = time.time()
        self.last_autosave_version = snap.version
        return rev

    def needs_autosave(self) -> bool:
        return self.history.is_modified and self.doc.version != self.last_autosave_version

    def save_as(self, parent_dir: Path, name: str) -> "ProjectSession":
        """사본 만들기: 새 프로젝트 ID, 개체 ID 유지, 잠금·자동 저장·복구본은 복사하지 않는다. 원본은 바꾸지 않는다.
        새 세션을 돌려주고, 이 세션(원본)의 잠금은 호출한 쪽이 close()로 푼다."""
        target = Path(parent_dir) / safe_dir_name(name)
        if target.resolve() == self.root:
            raise StorageError("error.storage.same_path")
        if target.exists() and any(target.iterdir()):
            raise StorageError("error.storage.dir_not_empty", path=str(target))
        snap = self.doc.snapshot()
        new_info = snap.info.model_copy(update={"id": new_id(), "name": name, "copied_from": snap.info.id,
                                                "created_at": time.time()})
        parts = snap.to_parts()
        from ..core.fsutil import dump_json

        parts["info"] = dump_json({"info": new_info.model_dump(mode="json"), "part": "info", "schema_version": 1})
        doc = ProjectDocument.from_parts(parts)
        doc.extensions = doc.extensions.model_copy(update={"branches": ()})    # 버전이 가리키는 세대는 원본에만 있다
        store = ProjectStore(target, self.store.revisions_keep)
        store.init_dirs()
        for sub in ("assets", "analysis", "ai_history"):
            src = self.root / sub
            if src.is_dir() and any(src.iterdir()):
                shutil.copytree(src, target / sub, dirs_exist_ok=True)
        lock = ProjectLock(target)
        lock.acquire()
        s = ProjectSession(target, doc, store, lock, self.history.limit)
        s.save("save_as")
        return s

    # ---- 곡 버전(이름 붙인 세대). 이름이 붙은 세대는 오래된 세대를 정리할 때 남는다
    def save_version(self, name: str, description: str = "") -> Branch:
        """지금 상태를 세대로 저장하고 이름을 붙인다. 이름 목록도 문서이므로 이어서 한 번 더 저장한다."""
        rev = self.save("version")
        v = Branch(id=new_id(), name=name, base_revision=rev, created_at=time.time(), description=description)
        self.history.execute(SetVersions((*self.doc.extensions.branches, v)))
        self.save("version_name")
        return v

    def restore_version(self, version_id: str, backup_name: str) -> None:
        """그 버전의 내용으로 되돌린다. 지금 상태는 backup_name 버전으로 먼저 남긴다. 버전 목록은 지금 것을 유지한다.
        실행 취소 기록은 비우고 '저장 안 됨' 상태가 된다. 화면은 문서를 다시 연결해야 한다."""
        v = next((b for b in self.doc.extensions.branches if b.id == version_id), None)
        if v is None or not v.base_revision:
            raise StorageError("error.shared.no_version")
        try:
            doc = ProjectDocument.from_parts(self.store.read_revision(self.root / "revisions", v.base_revision)[0])
        except (OSError, ValueError, KeyError, SonariaError) as e:
            raise StorageError("error.shared.no_version") from e
        self.save_version(backup_name)
        doc.info = self.doc.info
        doc.extensions = doc.extensions.model_copy(update={"branches": self.doc.extensions.branches})
        self.doc = doc
        self.history = CommandHistory(doc, limit=self.history.limit)
        self.history.mark_unsaved()
        self.history.note("restore", "history.version", name=v.name)
        self.last_autosave_version = -1

    def close(self) -> None:
        self.lock.release()

    def dispose(self, yield_fn=None) -> None:
        """닫은 뒤 메모리 정리(작업 스레드에서 호출). 실행 취소 기록과 문서를 조금씩 비운다."""
        self.history.clear()
        self.history.entries.clear()
        self.doc.dispose(yield_fn)

    @property
    def manifest_file(self) -> Path:
        return self.root / MANIFEST
