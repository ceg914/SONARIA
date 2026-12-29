"""OST 작업 공간 저장: workspace.json(곡 목록과 세계관), motifs/·presets/(공유 자료, 파일 하나에 하나).

프로젝트는 스스로 완결된 폴더로 남는다. 작업 공간은 프로젝트 파일을 읽기만 하고, 고치는 일은 프로젝트를 연 세션이 한다
(예외: 프로젝트 ID를 새로 줄 때). 두 창이 같은 작업 공간을 고치면 나중에 저장하는 쪽이 알림을 받고 최신 내용을 다시 읽는다.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from pydantic import ValidationError

from ..core.errors import StorageError
from ..core.fsutil import atomic_write_bytes, dump_json
from ..model.entities import Extensions, SharedItem, Timing, Workspace, WorkspaceProject, new_id
from ..model.shared import digest
from ..model.timebase import PPQ, TempoMap
from .migrations import is_legacy_v0
from .session import ProjectSession, safe_dir_name
from .store import ProjectStore

log = logging.getLogger("sonaria.workspace")

FILE = "workspace.json"
FOLDERS = {"motif": "motifs", "chain": "presets"}


@dataclass
class SongInfo:
    """프로젝트를 열지 않고 읽은 요약. state: ok, missing(폴더 없음), broken(읽지 못함), legacy(이전 형식), other(다른 프로젝트가 들어 있음)."""
    entry: WorkspaceProject
    root: Path
    state: str = "ok"
    name: str = ""
    bpm: float = 0.0
    key: tuple[str, str] | None = None
    seconds: float = 0.0
    tracks: int = 0
    revision: str = ""
    saved_at: float = 0.0
    versions: int = 0
    links: tuple = ()


@dataclass
class Impact:
    """공유본 하나를 참조하는 곡."""
    song: SongInfo
    places: int
    stale: int = 0      # 참조하지만 아직 공유본의 지금 내용을 받지 않은 자리


@dataclass
class Items:
    items: list[SharedItem] = field(default_factory=list)
    broken: list[str] = field(default_factory=list)


def read_song(entry: WorkspaceProject, root: Path) -> SongInfo:
    s = SongInfo(entry, root, name=entry.name)
    st = ProjectStore(root)
    if not st.manifest_path.is_file():
        s.state = "legacy" if root.is_dir() and is_legacy_v0(root) else "missing" if not (root / "revisions").is_dir() else "broken"
        return s
    try:
        man = st.read_manifest()
        rev = man["current_revision"]
        d = root / "revisions" / rev
        meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))

        def part(n: str) -> dict:
            raw = (d / f"{n}.json").read_bytes()
            if hashlib.sha256(raw).hexdigest() != meta["files"][n]:
                raise ValueError(n)
            return json.loads(raw)

        if man["project_id"] != entry.project_id:
            s.state = "other"
            return s
        timing, arr = Timing.model_validate(part("timing")["timing"]), part("arrangement")
        ext = Extensions.model_validate(part("extensions")["extensions"])
        end = max((c["start_tick"] + c["length_tick"] for c in arr["clips"]), default=0)
        s.name, s.revision, s.saved_at = man["name"], rev, float(meta.get("saved_at", 0.0))
        s.bpm, s.key = timing.tempo[0].bpm, (timing.key[0].tonic, timing.key[0].mode) if timing.key else None
        s.seconds = TempoMap(list(timing.tempo), timing.sample_rate, PPQ).tick_to_sample(end) / timing.sample_rate
        s.tracks, s.versions, s.links = len(arr["tracks"]), len(ext.branches), ext.links
    except (OSError, ValueError, KeyError, TypeError, StorageError) as e:    # ValidationError는 ValueError다
        log.warning("곡 요약을 읽지 못했습니다: %s", type(e).__name__)
        s.state = "broken"
    return s


class WorkspaceStore:
    def __init__(self, root: Path, ws: Workspace, sha: str = ""):
        self.root, self.ws, self._sha = Path(root).resolve(), ws, sha

    # ---- 만들기·열기·저장
    @classmethod
    def create(cls, parent: Path, name: str) -> "WorkspaceStore":
        root = Path(parent) / safe_dir_name(name)
        if root.exists() and any(root.iterdir()):
            raise StorageError("error.storage.dir_not_empty", path=str(root))
        s = cls(root, Workspace(id=new_id(), name=name))
        for d in ("projects", *FOLDERS.values()):
            (s.root / d).mkdir(parents=True, exist_ok=True)
        s._save(s.ws)
        return s

    @classmethod
    def open(cls, path: Path) -> "WorkspaceStore":
        root = Path(path)
        root = (root.parent if root.is_file() else root).resolve()
        f = root / FILE
        if not f.is_file():
            raise StorageError("error.workspace.not_workspace", path=str(root))
        raw = f.read_bytes()
        try:
            d = json.loads(raw)
            v = int(d.get("schema_version", 0))
            if v > 2:
                raise StorageError("error.storage.schema_too_new", version=v)
            if v == 1:      # 1판: 공유 자료 경로 목록이 있었다. 파일은 폴더에 그대로 있으므로 목록만 뺀다
                d = {k: x for k, x in d.items() if k not in ("motifs", "presets")} | {"schema_version": 2}
                atomic_write_bytes(root / "workspace.v1.json", raw)
            ws = Workspace.model_validate(d)
        except StorageError:
            raise
        except (ValueError, AttributeError, TypeError) as e:
            raise StorageError("error.workspace.broken", path=str(f)) from e
        return cls(root, ws, hashlib.sha256(raw).hexdigest())

    def _save(self, ws: Workspace) -> None:
        f = self.root / FILE
        if f.is_file() and hashlib.sha256(f.read_bytes()).hexdigest() != self._sha:
            new = WorkspaceStore.open(self.root)
            self.ws, self._sha = new.ws, new._sha
            raise StorageError("error.workspace.changed")
        self._sha = atomic_write_bytes(f, dump_json(ws.model_dump(mode="json")))
        self.ws = ws

    def update(self, **kw) -> None:
        """이름, 세계관, 곡 목록을 바꿔 저장한다. 실패하면 메모리의 값도 바꾸지 않는다."""
        self._save(Workspace.model_validate({**self.ws.model_dump(), **{k: v.model_dump() if hasattr(v, "model_dump") else v for k, v in kw.items()}}))

    # ---- 곡
    def path_of(self, e: WorkspaceProject) -> Path:
        p = Path(*PurePosixPath(e.path).parts)
        return p if p.is_absolute() else Path(os.path.normpath(self.root / p))

    def _rel(self, root: Path) -> str:
        root = Path(root).resolve()
        try:
            return Path(os.path.relpath(root, self.root)).as_posix()
        except ValueError:      # Windows에서 드라이브가 다르다
            return root.as_posix()

    def entry(self, project_id: str) -> WorkspaceProject:
        for e in self.ws.projects:
            if e.project_id == project_id:
                return e
        raise StorageError("error.workspace.no_song")

    def songs(self) -> list[SongInfo]:
        return [read_song(e, self.path_of(e)) for e in self.ws.projects]

    @staticmethod
    def _identify(root: Path) -> tuple[str, str]:
        st = ProjectStore(root)
        if not st.manifest_path.is_file():
            raise StorageError("error.workspace.legacy" if Path(root).is_dir() and is_legacy_v0(Path(root)) else "error.storage.not_project", path=str(root))
        try:
            man = st.read_manifest()
            return man["project_id"], man["name"]
        except (ValueError, KeyError, OSError) as e:
            raise StorageError("error.workspace.broken", path=str(st.manifest_path)) from e

    def add(self, root: Path) -> WorkspaceProject:
        """프로젝트 폴더를 목록에 넣는다. 파일을 옮기거나 복사하지 않는다.
        ID가 같은 다른 폴더가 이미 있으면 error.workspace.duplicate_id다. 부르는 쪽이 renew_id로 새 ID를 준 뒤 다시 넣는다(TD-15)."""
        root = Path(root).resolve()
        root = root.parent if root.is_file() else root
        pid, name = self._identify(root)
        for e in self.ws.projects:
            if e.project_id == pid:
                if self.path_of(e).resolve() == root:
                    raise StorageError("error.workspace.already", name=e.name)
                raise StorageError("error.workspace.duplicate_id", name=e.name, path=str(self.path_of(e)))
        new = WorkspaceProject(project_id=pid, path=self._rel(root), name=name)
        self.update(projects=[*(e.model_dump() for e in self.ws.projects), new.model_dump()])
        return new

    @staticmethod
    def renew_id(root: Path) -> str:
        """폴더를 복사해 ID가 겹친 프로젝트에 새 ID를 준다. 원본 ID는 copied_from에 남는다. 다른 프로그램이 열고 있으면 ProjectLocked."""
        s = ProjectSession.open(Path(root), verify_resources=False).session
        try:
            i = s.doc.info
            s.doc.info = i.model_copy(update={"id": new_id(), "copied_from": i.id})
            s.save("renew_id")
            return s.doc.info.id
        finally:
            s.close()

    def change(self, project_id: str, **kw) -> None:
        self.entry(project_id)
        self.update(projects=[{**e.model_dump(), **kw} if e.project_id == project_id else e.model_dump() for e in self.ws.projects])

    def remove(self, project_id: str) -> None:
        """목록에서만 뺀다. 프로젝트 폴더는 지우지 않는다."""
        self.entry(project_id)
        self.update(projects=[e.model_dump() for e in self.ws.projects if e.project_id != project_id])

    def move(self, project_id: str, step: int) -> None:
        ps = list(self.ws.projects)
        i = ps.index(self.entry(project_id))
        j = min(max(i + step, 0), len(ps) - 1)
        ps.insert(j, ps.pop(i))
        self.update(projects=[e.model_dump() for e in ps])

    def relink(self, project_id: str, root: Path) -> None:
        """옮긴 폴더와 다시 잇는다. 다른 프로젝트면 거부한다."""
        root = Path(root).resolve()
        root = root.parent if root.is_file() else root
        pid, name = self._identify(root)
        if pid != project_id:
            raise StorageError("error.workspace.other_project", name=name)
        self.change(project_id, path=self._rel(root), name=name)

    def find_moved(self) -> list[tuple[str, Path]]:
        """없어진 곡을 작업 공간 폴더 안(두 단계까지)에서 ID로 찾는다. 같은 ID가 둘이면 고르지 않는다. 잇지는 않는다."""
        lost = {s.entry.project_id for s in self.songs() if s.state in ("missing", "other")}
        found: dict[str, list[Path]] = {}
        for pat in ("*/project.sonaria", "*/*/project.sonaria") if lost else ():
            for f in self.root.glob(pat):
                try:
                    pid = self._identify(f.parent)[0]
                except StorageError:
                    continue
                if pid in lost:
                    found.setdefault(pid, []).append(f.parent)
        return [(k, v[0]) for k, v in sorted(found.items()) if len(v) == 1]

    # ---- 공유 자료
    def items(self, kind: str) -> Items:
        out = Items()
        d = self.root / FOLDERS[kind]
        for f in sorted(d.glob("*.json")) if d.is_dir() else ():
            try:
                it = SharedItem.model_validate_json(f.read_bytes())
                if it.kind != kind or f.stem != it.id:
                    raise ValueError("이름이나 종류가 다름")
                out.items.append(it)
            except (OSError, ValidationError, ValueError):
                out.broken.append(f.name)
        out.items.sort(key=lambda i: (i.name, i.id))
        return out

    def item(self, kind: str, shared_id: str) -> SharedItem | None:
        return next((i for i in self.items(kind).items if i.id == shared_id), None)

    def put(self, item: SharedItem, expect: str | None = None) -> SharedItem:
        """공유 자료를 쓴다. 고칠 때는 expect에 화면이 보던 내용의 지문을 넘긴다. 그 사이 바뀌었으면 덮어쓰지 않는다."""
        cur = self.item(item.kind, item.id)
        if (digest(cur) if cur else None) != expect:
            raise StorageError("error.workspace.changed")
        item = item.model_copy(update={"updated_at": time.time()})
        atomic_write_bytes(self.root / FOLDERS[item.kind] / f"{item.id}.json", dump_json(item.model_dump(mode="json")))
        return item

    def drop(self, item: SharedItem) -> None:
        """공유본을 지운다. 이미 곡에 놓인 내용은 그대로 남는다."""
        (self.root / FOLDERS[item.kind] / f"{item.id}.json").unlink()

    def impact(self, item: SharedItem, songs: list[SongInfo] | None = None) -> list[Impact]:
        """이 공유본을 참조하는 곡. 저장된 파일을 기준으로 한다."""
        out, now = [], digest(item)
        for s in songs if songs is not None else self.songs():
            ks = [k for k in s.links if k.shared_id == item.id]
            if ks:
                out.append(Impact(s, len(ks), sum(k.digest != now for k in ks)))
        return out


def order_songs(songs: list[SongInfo], text: str = "", by: str = "order", status: str = "") -> list[SongInfo]:
    """찾기와 정렬. text의 낱말이 이름이나 태그에 모두 들어 있는 곡만 남긴다."""
    words = text.casefold().split()
    out = [s for s in songs if (not status or s.entry.status == status) and all(any(w in t.casefold() for t in (s.name, *s.entry.tags)) for w in words)]
    keys = {"name": lambda s: s.name.casefold(), "saved": lambda s: -s.saved_at, "length": lambda s: -s.seconds, "bpm": lambda s: s.bpm}
    return sorted(out, key=keys[by]) if by in keys else out

