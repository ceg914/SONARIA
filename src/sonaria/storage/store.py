"""프로젝트 디렉터리 저장소: 세대(revision) 쓰기·읽기, manifest 원자 교체, 손상 복구, 자동 저장, 오래된 세대 정리.

디렉터리:
  <프로젝트>/
    project.sonaria          manifest(JSON): 현재 세대와 보관 중인 세대 목록
    .sonaria.lock            잠금
    revisions/<세대>/        파일 조각 11개 + meta.json(조각별 SHA-256)
    autosave/<세대>/, autosave/latest.json   자동 저장(본 세대와 분리)
    recovery/                손상 세대 사본(원본은 지우지 않음)
    assets/ analysis/ exports/ ai_history/(edits.jsonl 변경 내역, p-<ID>.json 제안) branches/(아직 안 씀)

저장 순서(어디서 멈춰도 마지막 유효 세대가 남는다):
  1) revisions/.tmp-<세대>/에 조각·meta.json 쓰기(fsync)  2) 디렉터리 이름 바꾸기
  3) manifest 임시 파일 쓰기(fsync)  4) os.replace로 manifest 교체  5) 오래된 세대 정리
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .. import __version__
from ..core.errors import SchemaTooNew, StorageError, ValidationFailed
from ..core.fsutil import atomic_write_bytes, dump_json, fsync_dir, write_bytes_durable
from ..model.document import PART_NAMES, ProjectDocument
from ..model.entities import SCHEMA_VERSION

log = logging.getLogger("sonaria.storage")

MANIFEST = "project.sonaria"
FORMAT = "sonaria-project"
SUBDIRS = ("revisions", "autosave", "recovery", "assets", "analysis", "exports", "ai_history", "branches")


class FailureInjection(RuntimeError):
    """시험용: 지정한 지점에서 저장을 멈춘다."""


INJECTION_POINTS = ("after_first_part", "before_meta", "before_revision_rename", "before_manifest_write",
                    "before_manifest_replace", "before_prune")


@dataclass
class OpenReport:
    loaded_revision: str | None = None
    requested_revision: str | None = None
    skipped: list[dict] = field(default_factory=list)
    manifest_recovered: bool = False
    migrated: dict | None = None
    temp_removed: list[str] = field(default_factory=list)


def _hex8() -> str:
    return uuid.uuid4().hex[:8]


class ProjectStore:
    def __init__(self, root: Path, revisions_keep: int = 10):
        self.root = Path(root).resolve()
        self.revisions_keep = revisions_keep
        self.fail_at: str | None = None
        self.write_hook: Callable[[Path, bytes], None] | None = None  # 시험용 쓰기 오류 흉내
        self._io_lock = threading.Lock()  # 저장(본·자동)은 한 번에 하나

    # ---- 경로
    @property
    def manifest_path(self) -> Path:
        return self.root / MANIFEST

    def _inject(self, point: str) -> None:
        if self.fail_at == point:
            raise FailureInjection(point)

    def _write(self, path: Path, data: bytes) -> str:
        if self.write_hook is not None:
            self.write_hook(path, data)
        return write_bytes_durable(path, data)

    # ---- manifest
    def read_manifest(self) -> dict | None:
        p = self.manifest_path
        if not p.exists():
            return None
        d = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(d, dict) or d.get("format") != FORMAT:
            raise ValueError("manifest 형식 아님")
        if int(d.get("schema_version", 0)) > SCHEMA_VERSION:
            raise SchemaTooNew("error.storage.schema_too_new", version=d.get("schema_version"))
        return d

    def init_dirs(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        for s in SUBDIRS:
            (self.root / s).mkdir(exist_ok=True)

    # ---- 세대 쓰기
    def _write_revision_dir(self, base: Path, parts: dict[str, bytes], meta_extra: dict, prefix: str) -> tuple[str, dict]:
        base.mkdir(parents=True, exist_ok=True)
        seq = int(meta_extra.get("sequence", 0))
        rev = f"{prefix}{seq:06d}-{_hex8()}"
        tmp = base / f".tmp-{rev}"
        tmp.mkdir()
        try:
            hashes = {}
            for i, name in enumerate(PART_NAMES):
                hashes[name] = self._write(tmp / f"{name}.json", parts[name])
                if i == 0:
                    self._inject("after_first_part")
            self._inject("before_meta")
            meta = {"format": FORMAT, "revision": rev, "schema_version": SCHEMA_VERSION, "app_version": __version__,
                    "saved_at": time.time(), "files": hashes, **meta_extra}
            self._write(tmp / "meta.json", dump_json(meta))
            fsync_dir(tmp)
            self._inject("before_revision_rename")
            os.replace(tmp, base / rev)
            fsync_dir(base)
            return rev, meta
        except BaseException:
            shutil.rmtree(tmp, ignore_errors=True)  # 실패한 임시 세대 정리(유효 세대에는 손대지 않음)
            raise

    def save(self, parts: dict[str, bytes], info: dict, message: str = "", protect: set[str] | None = None) -> str:
        """새 세대를 쓰고 manifest를 교체한다. 실패하면 예외를 그대로 올리고 이전 세대는 그대로다."""
        with self._io_lock:
            self.init_dirs()
            try:
                man = self.read_manifest()
            except (ValueError, OSError):
                man = None  # 손상된 manifest는 새 manifest로 대체(세대 디렉터리는 그대로)
            revs = list(man["revisions"]) if man else []
            seq = (max((self._seq(r) for r in revs), default=0) + 1) if revs else self._scan_max_seq() + 1
            parent = man["current_revision"] if man else None
            rev, meta = self._write_revision_dir(self.root / "revisions", parts,
                                                 {"sequence": seq, "parent": parent, "message": message[:500]}, "r")
            revs.append(rev)
            keep = revs[-self.revisions_keep:]
            new_man = {"format": FORMAT, "schema_version": SCHEMA_VERSION, "app_version": __version__,
                       "project_id": info["id"], "name": info["name"], "current_revision": rev, "revisions": keep,
                       "updated_at": time.time(), "last_saved_path": str(self.root)}
            self._inject("before_manifest_write")
            data = dump_json(new_man)
            if self.write_hook is not None:
                self.write_hook(self.manifest_path, data)
            if self.fail_at == "before_manifest_replace":
                tmp = self.manifest_path.with_name(f".{MANIFEST}.{_hex8()}.tmp")
                write_bytes_durable(tmp, data)  # 교체 직전에 멈춘 상황 재현(임시 파일만 남음)
                raise FailureInjection("before_manifest_replace")
            atomic_write_bytes(self.manifest_path, data)
            self._inject("before_prune")
            self._prune(set(keep) | (protect or set()))
            return rev

    @staticmethod
    def _seq(rev: str) -> int:
        try:
            return int(rev[1:7])
        except ValueError:
            return 0

    def _scan_max_seq(self) -> int:
        d = self.root / "revisions"
        return max((self._seq(p.name) for p in d.iterdir() if p.is_dir() and not p.name.startswith(".")), default=0) \
            if d.is_dir() else 0

    def _prune(self, keep: set[str]) -> None:
        d = self.root / "revisions"
        for p in d.iterdir():
            if p.is_dir() and not p.name.startswith(".") and p.name not in keep:
                shutil.rmtree(p, ignore_errors=True)

    # ---- 읽기
    def read_revision(self, base: Path, rev: str) -> tuple[dict[str, bytes], dict]:
        d = base / rev
        meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        if int(meta.get("schema_version", 0)) > SCHEMA_VERSION:
            raise SchemaTooNew("error.storage.schema_too_new", version=meta.get("schema_version"))
        import hashlib

        parts = {}
        for name in PART_NAMES:
            raw = (d / f"{name}.json").read_bytes()
            if hashlib.sha256(raw).hexdigest() != meta["files"][name]:
                raise ValueError(f"해시 불일치: {name}")
            parts[name] = raw
        return parts, meta

    def scan_revisions(self) -> list[str]:
        """manifest 없이 세대 디렉터리를 훑는다(새 것부터)."""
        d = self.root / "revisions"
        if not d.is_dir():
            return []
        found = [p.name for p in d.iterdir() if p.is_dir() and not p.name.startswith(".") and (p / "meta.json").is_file()]
        return sorted(found, key=self._seq, reverse=True)

    def load(self, yield_fn=None) -> tuple[ProjectDocument, dict, OpenReport]:
        report = OpenReport()
        report.temp_removed = self.cleanup_temp()
        try:
            man = self.read_manifest()
        except SchemaTooNew:
            raise
        except (ValueError, OSError) as e:
            log.warning("manifest 손상(%s). 세대 디렉터리를 훑어 복구합니다", type(e).__name__)
            man = None
            report.manifest_recovered = True
        if man is not None:
            candidates = list(reversed(man["revisions"]))
            report.requested_revision = man["current_revision"]
            extra = [r for r in self.scan_revisions() if r not in candidates]
            candidates += extra
        else:
            if not self.manifest_path.exists() and not report.manifest_recovered:
                raise StorageError("error.storage.not_project", path=str(self.root))
            candidates = self.scan_revisions()
        for rev in candidates:
            try:
                parts, meta = self.read_revision(self.root / "revisions", rev)
                doc = ProjectDocument.from_parts(parts, yield_fn)
                report.loaded_revision = rev
                return doc, meta, report
            except SchemaTooNew:
                raise
            except (OSError, ValueError, KeyError, ValidationFailed) as e:
                report.skipped.append({"revision": rev, "error": type(e).__name__})
                self.quarantine(rev)
        raise StorageError("error.storage.no_valid_revision", detail=str(len(report.skipped)))

    def quarantine(self, rev: str) -> None:
        src = self.root / "revisions" / rev
        if src.exists():
            dst = self.root / "recovery" / f"corrupt-{rev}-{time.strftime('%Y%m%dT%H%M%S')}"
            dst.parent.mkdir(exist_ok=True)
            shutil.copytree(src, dst, dirs_exist_ok=True)

    def cleanup_temp(self) -> list[str]:
        removed = []
        for base in (self.root / "revisions", self.root / "autosave"):
            if base.is_dir():
                for p in base.glob(".tmp-*"):
                    shutil.rmtree(p, ignore_errors=True)
                    removed.append(p.name)
        for p in self.root.glob(f".{MANIFEST}.*.tmp"):
            p.unlink(missing_ok=True)
            removed.append(p.name)
        return removed

    # ---- 자동 저장(본 세대와 분리)
    def write_autosave(self, parts: dict[str, bytes], base_revision: str | None, doc_version: int) -> str:
        with self._io_lock:
            base = self.root / "autosave"
            prev = self.read_autosave_pointer()
            seq = (prev["sequence"] + 1) if prev else 1
            rev, _ = self._write_revision_dir(base, parts, {"sequence": seq, "parent": base_revision, "message": "autosave"},
                                              "a")
            atomic_write_bytes(base / "latest.json", dump_json({"revision": rev, "sequence": seq, "base_revision": base_revision,
                                                               "doc_version": doc_version, "saved_at": time.time()}))
            for p in base.iterdir():  # 최근 2개만 둔다
                if p.is_dir() and not p.name.startswith(".") and p.name != rev and (prev is None or p.name != prev["revision"]):
                    shutil.rmtree(p, ignore_errors=True)
            return rev

    def read_autosave_pointer(self) -> dict | None:
        p = self.root / "autosave" / "latest.json"
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) and "revision" in d else None
        except (OSError, ValueError):
            return None

    def load_autosave(self) -> tuple[ProjectDocument, dict] | None:
        ptr = self.read_autosave_pointer()
        if ptr is None:
            return None
        parts, meta = self.read_revision(self.root / "autosave", ptr["revision"])
        return ProjectDocument.from_parts(parts), ptr

    def clear_autosave(self) -> None:
        base = self.root / "autosave"
        if base.is_dir():
            (base / "latest.json").unlink(missing_ok=True)
            for p in base.iterdir():
                if p.is_dir():
                    shutil.rmtree(p, ignore_errors=True)
