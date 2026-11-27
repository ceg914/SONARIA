"""STEP 0 저장 PoC: 세대별 리비전 스냅샷 + 원자적 manifest 교체 + 잠금. 스키마는 STEP 1에서 확정한다.

디렉터리(MASTER_SPEC 3장 구조의 일부):
  projects/<project-id>/
    project.json                 # manifest: current_revision, history
    project.lock                 # 잠금(경로·호스트·PID)
    revisions/<revision-id>/     # composition.json, performance.json, mixer.json, ai.json, meta.json(해시)
    recovery/                    # 손상 리비전 격리
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import socket
import time
import uuid
from pathlib import Path
from typing import Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCHEMA_VERSION = 1
PPQ = 960


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class TempoPoint(_Strict):
    tick: int = Field(ge=0)
    bpm: float = Field(gt=0, le=1000)


class MeterPoint(_Strict):
    tick: int = Field(ge=0)
    numerator: int = Field(ge=1, le=64)
    denominator: Literal[1, 2, 4, 8, 16, 32]


class KeyPoint(_Strict):
    tick: int = Field(ge=0)
    tonic: str
    mode: str


class Note(_Strict):
    id: str
    track_id: str
    pitch: int = Field(ge=0, le=127)
    start_tick: int = Field(ge=0)
    length_tick: int = Field(gt=0)
    velocity: int = Field(ge=1, le=127)
    detune_cents: float = Field(default=0.0, ge=-100, le=100)
    protected: bool = False


class PerformanceOverride(_Strict):
    note_id: str
    timing_offset_ms: float = Field(default=0.0, ge=-500, le=500)
    duration_scale: float = Field(default=1.0, gt=0, le=4)
    velocity: int | None = Field(default=None, ge=1, le=127)
    articulation: str | None = None
    humanize_seed: int | None = None


class InstrumentRef(_Strict):
    id: str
    version: str


class Track(_Strict):
    id: str
    name: str
    kind: Literal["instrument", "audio", "group", "return", "master"]
    instrument: InstrumentRef | None = None
    gain_db: float = Field(default=0.0, le=24)
    pan: float = Field(default=0.0, ge=-1, le=1)
    mute: bool = False
    solo: bool = False
    protected: bool = False


class AISuggestionRecord(_Strict):
    id: str
    base_revision: str
    mode: str
    status: Literal["pending", "applied", "rejected", "stale"]
    reason: str
    operations: list[dict]


class Project(_Strict):
    schema_version: Literal[1] = SCHEMA_VERSION
    id: str
    name: str
    ppq: int = PPQ
    tempo_map: list[TempoPoint]
    meter_map: list[MeterPoint]
    key_map: list[KeyPoint]
    tracks: list[Track]
    notes: list[Note]
    performance: list[PerformanceOverride] = []
    master_gain_db: float = 0.0
    ai_suggestions: list[AISuggestionRecord] = []

    @field_validator("tempo_map")
    @classmethod
    def _tempo(cls, v):
        if not v or v[0].tick != 0 or any(b.tick <= a.tick for a, b in zip(v, v[1:])):
            raise ValueError("템포 맵은 tick 0에서 시작하고 엄격히 증가해야 합니다")
        return v

    @model_validator(mode="after")
    def _refs(self):
        tids = {t.id for t in self.tracks}
        if len(tids) != len(self.tracks):
            raise ValueError("트랙 ID 중복")
        nids = set()
        for n in self.notes:
            if n.track_id not in tids:
                raise ValueError(f"음표 {n.id}의 트랙 {n.track_id}가 없습니다")
            if n.id in nids:
                raise ValueError(f"음표 ID 중복: {n.id}")
            nids.add(n.id)
        for p in self.performance:
            if p.note_id not in nids:
                raise ValueError(f"표현 레이어가 없는 음표를 참조합니다: {p.note_id}")
        return self


# ---------------------------------------------------------------- 마이그레이션
def _migrate_0_to_1(d: dict) -> dict:
    """가상의 v0(템포를 단일 bpm 필드로 저장) → v1. 마이그레이션 계획 시험용."""
    d = dict(d)
    bpm = d.pop("bpm", 120.0)
    d.setdefault("tempo_map", [{"tick": 0, "bpm": bpm}])
    d.setdefault("meter_map", [{"tick": 0, "numerator": 4, "denominator": 4}])
    d.setdefault("key_map", [{"tick": 0, "tonic": "C", "mode": "major"}])
    d["schema_version"] = 1
    return d


MIGRATIONS: dict[int, Callable[[dict], dict]] = {0: _migrate_0_to_1}


def migrate(d: dict) -> dict:
    v = d.get("schema_version", 0)
    if v > SCHEMA_VERSION:
        raise ValueError(f"이 프로그램보다 새 스키마입니다(v{v}). 덮어쓰지 않고 읽기 전용으로 열어야 합니다")
    while v < SCHEMA_VERSION:
        d = MIGRATIONS[v](d)
        v = d["schema_version"]
    return d


# ---------------------------------------------------------------- 저장소
class ProjectLocked(RuntimeError):
    pass


class FailureInjection(RuntimeError):
    pass


def _fsync_dir(path: Path) -> None:
    if os.name == "nt":  # Windows는 디렉터리 fsync를 지원하지 않는다(파일 FlushFileBuffers + MoveFileEx로 대체 검토)
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write_file(path: Path, data: bytes) -> str:
    with open(path, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    return hashlib.sha256(data).hexdigest()


def _dump(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8")


PARTS = {
    "composition.json": lambda p: {k: p[k] for k in ("schema_version", "id", "name", "ppq", "tempo_map", "meter_map", "key_map", "tracks", "notes")},
    "performance.json": lambda p: {"performance": p["performance"]},
    "mixer.json": lambda p: {"master_gain_db": p["master_gain_db"]},
    "ai.json": lambda p: {"ai_suggestions": p["ai_suggestions"]},
}


class ProjectStore:
    def __init__(self, root: Path, session: str | None = None):
        self.root = Path(root).resolve()
        self.session = session or uuid.uuid4().hex
        self.fail_at: str | None = None  # 시험용 실패 주입 지점
        self._locked = False

    # ---- 잠금
    @property
    def lock_path(self) -> Path:
        return self.root / "project.lock"

    def acquire_lock(self) -> dict:
        info = {"pid": os.getpid(), "host": socket.gethostname(), "path": str(self.root), "session": self.session,
                "created": time.time()}
        if self.lock_path.exists():
            try:
                cur = json.loads(self.lock_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                cur = None
            if cur and cur.get("path") == str(self.root) and cur.get("session") != self.session:
                same_host = cur.get("host") == info["host"]
                if same_host and _pid_alive(int(cur.get("pid", -1))):
                    raise ProjectLocked(f"다른 세션이 이 프로젝트를 열고 있습니다(PID {cur.get('pid')})")
                if not same_host:
                    raise ProjectLocked(f"다른 컴퓨터({cur.get('host')})가 이 프로젝트를 열고 있을 수 있습니다")
                # 같은 호스트의 죽은 PID → 오래된 잠금으로 보고 인수
            # 경로가 다르면 복사된 잠금 파일: 사본 열기를 막지 않는다(MASTER_SPEC 3장)
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.lock_path.with_suffix(".lock.tmp")
        _write_file(tmp, _dump(info))
        os.replace(tmp, self.lock_path)
        self._locked = True
        return info

    def release_lock(self) -> None:
        if self._locked and self.lock_path.exists():
            try:
                cur = json.loads(self.lock_path.read_text(encoding="utf-8"))
                if cur.get("session") == self.session:
                    self.lock_path.unlink()
            except (OSError, ValueError):
                pass
        self._locked = False

    # ---- 저장
    def _inject(self, point: str) -> None:
        if self.fail_at == point:
            raise FailureInjection(point)

    def manifest(self) -> dict | None:
        p = self.root / "project.json"
        if not p.exists():
            return None
        return json.loads(p.read_text(encoding="utf-8"))

    def save(self, project: Project, message: str = "") -> str:
        Project.model_validate(project.model_dump())  # 저장 직전 재검증
        rev = time.strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8]
        revdir = self.root / "revisions"
        revdir.mkdir(parents=True, exist_ok=True)
        tmp = revdir / f".tmp-{rev}"
        tmp.mkdir()
        data = project.model_dump(mode="json")
        hashes = {}
        for i, (name, sel) in enumerate(PARTS.items()):
            hashes[name] = _write_file(tmp / name, _dump(sel(data)))
            if i == 0:
                self._inject("after_first_part")
        old = self.manifest()
        meta = {"revision": rev, "parent": old["current_revision"] if old else None, "message": message,
                "schema_version": SCHEMA_VERSION, "files": hashes, "saved": time.time()}
        _write_file(tmp / "meta.json", _dump(meta))
        _fsync_dir(tmp)
        self._inject("before_revision_rename")
        os.replace(tmp, revdir / rev)
        _fsync_dir(revdir)
        self._inject("before_manifest_replace")
        hist = (old["history"] if old else []) + [rev]
        man = {"schema_version": SCHEMA_VERSION, "project_id": project.id, "current_revision": rev,
               "history": hist[-50:], "updated": time.time()}
        mtmp = self.root / "project.json.tmp"
        _write_file(mtmp, _dump(man))
        self._inject("before_manifest_rename")
        os.replace(mtmp, self.root / "project.json")
        _fsync_dir(self.root)
        return rev

    # ---- 불러오기 + 복구
    def _load_revision(self, rev: str) -> Project:
        d = self.root / "revisions" / rev
        meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        merged: dict = {}
        for name, h in meta["files"].items():
            raw = (d / name).read_bytes()
            if hashlib.sha256(raw).hexdigest() != h:
                raise ValueError(f"리비전 {rev}의 {name} 해시 불일치")
            merged.update(json.loads(raw))
        return Project.model_validate(migrate(merged))

    def load(self) -> tuple[Project, dict]:
        man = self.manifest()
        if man is None:
            raise FileNotFoundError("project.json이 없습니다")
        report = {"requested": man["current_revision"], "loaded": None, "skipped": []}
        for rev in reversed(man["history"]):
            try:
                p = self._load_revision(rev)
                report["loaded"] = rev
                return p, report
            except (OSError, ValueError, KeyError) as e:
                report["skipped"].append({"revision": rev, "error": str(e)})
                self._quarantine(rev)
        raise ValueError(f"유효한 리비전이 없습니다: {report}")

    def _quarantine(self, rev: str) -> None:
        src = self.root / "revisions" / rev
        if src.exists():
            dst = self.root / "recovery" / f"corrupt-{rev}"
            dst.parent.mkdir(exist_ok=True)
            shutil.copytree(src, dst, dirs_exist_ok=True)  # 원본 손상본은 지우지 않고 사본만 격리

    def cleanup_temp(self) -> list[str]:
        """중단으로 남은 임시 파일/디렉터리 정리(유효 세대에는 손대지 않음)."""
        removed = []
        for p in (self.root / "revisions").glob(".tmp-*"):
            shutil.rmtree(p)
            removed.append(p.name)
        m = self.root / "project.json.tmp"
        if m.exists():
            m.unlink()
            removed.append(m.name)
        return removed


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes  # Windows: OpenProcess로 확인(미검증 경로)

        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
        if h:
            ctypes.windll.kernel32.CloseHandle(h)
            return True
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def sample_project() -> Project:
    """fixture: 템포/박자, 2개 악기 트랙, 음표, 표현 레이어, 믹서 값, AI 제안."""
    tr = [Track(id="harp-01", name="하프", kind="instrument", instrument=InstrumentRef(id="vsco2ce.harp", version="1.1.0")),
          Track(id="flute-01", name="플루트", kind="instrument", instrument=InstrumentRef(id="vsco2ce.flute_ks", version="1.1.0"),
                gain_db=-3.0, pan=0.2)]
    notes = []
    for i, k in enumerate([62, 65, 69, 72, 74, 72, 69, 65]):
        notes.append(Note(id=f"n-{i + 1:02d}", track_id="harp-01", pitch=k, start_tick=i * 480, length_tick=480, velocity=80))
    for i, k in enumerate([74, 76, 77, 81]):
        notes.append(Note(id=f"f-{i + 1:02d}", track_id="flute-01", pitch=k, start_tick=i * 960, length_tick=900, velocity=70,
                          protected=(i == 0)))
    return Project(id="fixture-ost-forest", name="달빛 숲의 테마", tempo_map=[TempoPoint(tick=0, bpm=96.0), TempoPoint(tick=7680, bpm=88.0)],
                   meter_map=[MeterPoint(tick=0, numerator=3, denominator=4)], key_map=[KeyPoint(tick=0, tonic="D", mode="dorian")],
                   tracks=tr, notes=notes,
                   performance=[PerformanceOverride(note_id="n-01", timing_offset_ms=8.0, duration_scale=1.05, velocity=72, humanize_seed=42)],
                   master_gain_db=-1.5,
                   ai_suggestions=[AISuggestionRecord(id="s-1", base_revision="fixture-r1", mode="performer", status="pending",
                                                      reason="하프의 강약을 조절합니다.",
                                                      operations=[{"type": "update_performance", "note_id": "n-02", "velocity": 76}])])


def finite_everywhere(obj) -> bool:
    if isinstance(obj, float):
        return math.isfinite(obj)
    if isinstance(obj, dict):
        return all(finite_everywhere(v) for v in obj.values())
    if isinstance(obj, list):
        return all(finite_everywhere(v) for v in obj)
    return True
