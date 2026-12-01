"""누락 리소스 검사: 악기 원본 파일과 프로젝트 자산(경로·크기·해시)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from ..core.fsutil import sha256_file
from ..model.document import ProjectDocument


@dataclass(frozen=True)
class MissingResource:
    kind: str     # instrument / asset
    id: str
    path: str
    reason: str   # missing / hash_mismatch / size_mismatch / outside_project


def resolve(project_dir: Path, path: str) -> Path:
    p = Path(path)
    return p if p.is_absolute() else (Path(project_dir) / p)


def check_resources(doc: ProjectDocument, project_dir: Path, verify_hash: bool = True) -> list[MissingResource]:
    out: list[MissingResource] = []
    root = Path(project_dir).resolve()
    for inst in sorted(doc.instruments.values(), key=lambda i: i.id):
        if inst.source_kind != "file" or not inst.source or inst.engine == "testpulse":
            continue  # 라이브러리 참조는 STEP 3 악기 관리자가 확인한다
        p = resolve(root, inst.source)
        if not p.is_file():
            out.append(MissingResource("instrument", inst.id, inst.source, "missing"))
        elif verify_hash and inst.sha256 and sha256_file(p) != inst.sha256:
            out.append(MissingResource("instrument", inst.id, inst.source, "hash_mismatch"))
    for a in sorted(doc.assets.values(), key=lambda a: a.id):
        p = (root / a.path).resolve()
        if os.path.commonpath([str(p), str(root)]) != str(root):
            out.append(MissingResource("asset", a.id, a.path, "outside_project"))
            continue
        if not p.is_file():
            out.append(MissingResource("asset", a.id, a.path, "missing"))
        elif p.stat().st_size != a.size:
            out.append(MissingResource("asset", a.id, a.path, "size_mismatch"))
        elif verify_hash and sha256_file(p) != a.sha256:
            out.append(MissingResource("asset", a.id, a.path, "hash_mismatch"))
    return out
