"""음원 색인(SQLite). 사용자 파일은 있던 자리에 두고 경로·크기·SHA-256만 적는다. 지워도 음원 파일은 지우지 않는다.

색인은 음원에서 다시 만들 수 있는 자료다. 열 수 없으면 옆으로 옮겨 두고 새로 만든다.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path

from ..core.errors import SonariaError
from .scan import SUPPORTED, ScanResult, scan_file

SCHEMA = 2
_DDL = """
CREATE TABLE files(id TEXT PRIMARY KEY, path TEXT NOT NULL UNIQUE, size INTEGER NOT NULL, mtime REAL NOT NULL, sha256 TEXT NOT NULL,
  samples_digest TEXT NOT NULL, sample_count INTEGER NOT NULL, missing_samples TEXT NOT NULL, warnings TEXT NOT NULL,
  pack_id TEXT NOT NULL DEFAULT '', license TEXT NOT NULL DEFAULT '', source_url TEXT NOT NULL DEFAULT '',
  redistribution TEXT NOT NULL DEFAULT 'unknown', added REAL NOT NULL);
CREATE TABLE patches(id TEXT PRIMARY KEY, file_id TEXT NOT NULL REFERENCES files(id) ON DELETE CASCADE, name TEXT NOT NULL,
  engine TEXT NOT NULL, bank INTEGER NOT NULL, program INTEGER NOT NULL, caps TEXT NOT NULL, profile_id TEXT NOT NULL DEFAULT '',
  listening TEXT NOT NULL DEFAULT 'not_done');
CREATE INDEX files_sha ON files(sha256);
"""
_DDL2 = """
CREATE TABLE packs(key TEXT PRIMARY KEY, id TEXT NOT NULL, version TEXT NOT NULL, name TEXT NOT NULL, path TEXT NOT NULL, manifest_sha256 TEXT NOT NULL,
  size INTEGER NOT NULL, license TEXT NOT NULL, source_url TEXT NOT NULL, redistribution TEXT NOT NULL, installed REAL NOT NULL, op TEXT NOT NULL DEFAULT '');
ALTER TABLE files ADD COLUMN target TEXT NOT NULL DEFAULT '';
ALTER TABLE patches ADD COLUMN played INTEGER NOT NULL DEFAULT 0;
"""


class LibraryError(SonariaError):
    pass


def _sha256(path: Path, token=None) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(1 << 20):
            if token is not None:
                token.check()
            h.update(b)
    return h.hexdigest()


def _samples_digest(path: Path, scan: ScanResult) -> str:
    """SFZ가 가리키는 샘플의 이름과 크기. 전부 해시하면 수 GB를 읽으므로 크기만 본다(내용이 바뀐 것은 잡지 못한다)."""
    h = hashlib.sha256()
    for s in scan.samples:
        h.update(f"{s}\0{(path.parent / s).stat().st_size}\n".encode())
    return h.hexdigest() if scan.samples else ""


class LibraryIndex:
    def __init__(self, db: Path):
        self.db = Path(db)
        self.recovered: Path | None = None
        self._lock = threading.RLock()
        try:
            self._prepare()
        except sqlite3.DatabaseError:
            self.recovered = self.db.with_name(f"{self.db.name}.damaged-{int(time.time())}")
            os.replace(self.db, self.recovered)
            self._prepare()

    def _connect(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.db, timeout=10)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        return c

    def _prepare(self) -> None:
        self.db.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as c:
            v = c.execute("PRAGMA user_version").fetchone()[0]
            if v > SCHEMA:
                raise LibraryError("library.error.newer_index")
            if v < SCHEMA:
                c.executescript("BEGIN;" + (_DDL if v == 0 else "") + _DDL2 + f"PRAGMA user_version={SCHEMA};COMMIT;")

    # ------------------------------------------------------------ 등록
    def register(self, path: Path, token=None, **meta) -> tuple[str, bool]:
        """(파일 ID, 새로 등록했는지). 같은 내용이 이미 있으면 그 ID를 준다. 등록돼 있던 파일이 사라졌으면 경로를 잇는다."""
        path = Path(path).resolve()
        scan = scan_file(path)
        sha, digest, st = _sha256(path, token), _samples_digest(path, scan), path.stat()
        bad = set(meta) - {"license", "source_url", "redistribution", "pack_id", "target"}
        if bad:
            raise TypeError(bad)
        with self._lock, closing(self._connect()) as c, c:
            same_path = c.execute("SELECT * FROM files WHERE path=?", (str(path),)).fetchone()
            if same_path is not None and same_path["sha256"] == sha:
                c.execute("UPDATE files SET missing_samples=?, samples_digest=?, sample_count=?, mtime=? WHERE id=?",
                          (json.dumps(scan.missing_samples), digest, len(scan.samples), st.st_mtime, same_path["id"]))
                return same_path["id"], False
            if same_path is not None:  # 같은 자리의 내용이 바뀜. 사용자가 다시 등록했으므로 새 파일로 바꾼다
                c.execute("DELETE FROM files WHERE id=?", (same_path["id"],))
            # SFZ는 글이 같아도 샘플이 다를 수 있어 샘플 목록까지 같아야 같은 음원으로 본다
            for dup in c.execute("SELECT * FROM files WHERE sha256=? AND samples_digest=?", (sha, digest)).fetchall():
                if not Path(dup["path"]).is_file():
                    c.execute("UPDATE files SET path=?, mtime=?, pack_id=? WHERE id=?", (str(path), st.st_mtime, meta.get("pack_id", ""), dup["id"]))
                return dup["id"], False
            fid = hashlib.sha256(f"{sha}{digest}".encode()).hexdigest()[:24]
            c.execute("INSERT INTO files VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (fid, str(path), st.st_size, st.st_mtime, sha, digest, len(scan.samples), json.dumps(scan.missing_samples),
                       json.dumps(scan.warnings), meta.get("pack_id", ""), meta.get("license", ""), meta.get("source_url", ""),
                       meta.get("redistribution", "unknown"), time.time(), meta.get("target", "")))
            c.executemany("INSERT OR IGNORE INTO patches(id,file_id,name,engine,bank,program,caps) VALUES(?,?,?,?,?,?,?)",
                          [(f"{fid}:{p.bank}:{p.program}", fid, p.name, p.engine, p.bank, p.program, json.dumps(p.caps()))
                           for p in scan.patches])
            return fid, True

    def register_folder(self, folder: Path, token=None, progress=None) -> dict:
        """폴더 아래의 지원 파일을 모두 등록한다. 읽지 못한 파일은 이유와 함께 돌려주고 나머지를 계속한다."""
        files = sorted(p for p in Path(folder).rglob("*") if p.suffix.lower() in SUPPORTED and p.is_file())
        out = {"added": [], "known": [], "failed": []}
        for i, p in enumerate(files):
            if token is not None:
                token.check()
            try:
                fid, new = self.register(p, token)
                out["added" if new else "known"].append(fid)
            except (SonariaError, OSError) as e:
                out["failed"].append((str(p), getattr(e, "message", type(e).__name__)))
            if progress is not None:
                progress((i + 1) / len(files))
        return out

    def relink(self, file_id: str, path: Path, token=None) -> None:
        """누락된 음원을 새 위치에 잇는다. 내용(SHA-256)이 다르면 거절한다."""
        path = Path(path).resolve()
        row = self.file(file_id)
        if row is None:
            raise LibraryError("library.error.unknown_file")
        scan = scan_file(path)
        if _sha256(path, token) != row["sha256"]:
            raise LibraryError("library.error.hash_mismatch")
        with self._lock, closing(self._connect()) as c, c:
            other = c.execute("SELECT id FROM files WHERE path=? AND id<>?", (str(path), file_id)).fetchone()
            if other is not None:
                raise LibraryError("library.error.path_in_use")
            c.execute("UPDATE files SET path=?, mtime=?, missing_samples=?, sample_count=? WHERE id=?",
                      (str(path), path.stat().st_mtime, json.dumps(scan.missing_samples), len(scan.samples), file_id))

    def remove(self, file_id: str) -> None:
        with self._lock, closing(self._connect()) as c, c:
            c.execute("DELETE FROM files WHERE id=?", (file_id,))

    def set_profile(self, patch_id: str, profile_id: str) -> None:
        """이 음색이 어떤 악기인지는 사용자가 정한다. 이름만 보고 잇지 않는다."""
        with self._lock, closing(self._connect()) as c, c:
            c.execute("UPDATE patches SET profile_id=? WHERE id=?", (profile_id, patch_id))

    def set_played(self, patch_id: str) -> None:
        """미리 듣기에서 소리가 난 음색. 사람이 듣고 판정한 것(listening)과 다르다."""
        with self._lock, closing(self._connect()) as c, c:
            c.execute("UPDATE patches SET played=1 WHERE id=?", (patch_id,))

    # ------------------------------------------------------------ 조회
    def file(self, file_id: str) -> dict | None:
        with self._lock, closing(self._connect()) as c:
            r = c.execute("SELECT * FROM files WHERE id=?", (file_id,)).fetchone()
        return dict(r) if r else None

    def find_by_hash(self, sha256: str) -> list[str]:
        """같은 내용이면서 지금 있는 파일 경로(프로젝트의 누락 음원을 이을 후보)."""
        with self._lock, closing(self._connect()) as c:
            rows = c.execute("SELECT path FROM files WHERE sha256=?", (sha256,)).fetchall()
        return [r["path"] for r in rows if Path(r["path"]).is_file()]

    def search(self, text: str = "", engine: str = "", state: str = "") -> list[dict]:
        """state: '' 전체, 'ready' 바로 쓸 수 있음, 'problem' 파일이나 샘플이 없음. 낱말은 모두 들어 있어야 한다."""
        q = "SELECT p.*, f.path, f.sha256, f.missing_samples, f.warnings, f.license, f.redistribution, f.source_url, f.pack_id, f.target FROM patches p JOIN files f ON f.id=p.file_id"
        cond, args = [], []
        for w in text.split():
            w = w.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            cond.append("(p.name LIKE ? ESCAPE '\\' OR f.path LIKE ? ESCAPE '\\')")
            args += [f"%{w}%"] * 2
        if engine:
            cond.append("p.engine=?")
            args.append(engine)
        if cond:
            q += " WHERE " + " AND ".join(cond)
        with self._lock, closing(self._connect()) as c:
            rows = [dict(r) for r in c.execute(q + " ORDER BY f.path, p.bank, p.program", args)]
        exists: dict[str, bool] = {}
        out = []
        for r in rows:
            r["caps"] = json.loads(r["caps"])
            r["missing_samples"], r["warnings"] = json.loads(r["missing_samples"]), json.loads(r["warnings"])
            ok = exists.setdefault(r["path"], Path(r["path"]).is_file())
            r["state"] = "missing_file" if not ok else "missing_samples" if r["missing_samples"] else "ready"
            if not state or (state == "ready") == (r["state"] == "ready"):
                out.append(r)
        return out

    def counts(self) -> dict:
        """목표 대비 집계에 쓸 실제 수. 이름만 있는 목표 악기는 여기에 없다."""
        rows = self.search()
        return {"files": len({r["file_id"] for r in rows}), "patches": len(rows), "ready": sum(r["state"] == "ready" for r in rows),
                "profile_linked": sum(bool(r["profile_id"]) for r in rows),
                "redistribution_allowed": sum(r["redistribution"] == "allowed" for r in rows),
                "listening_passed": sum(r["listening"] == "passed" for r in rows)}
