"""파일 쓰기 도구: 원자적 교체, fsync, 해시."""
from __future__ import annotations

import hashlib
import json
import os
import uuid
from pathlib import Path


def fsync_dir(path: Path) -> None:
    """디렉터리 항목을 디스크에 반영. Windows는 디렉터리 fsync를 지원하지 않는다(파일 단위 flush로 대체)."""
    if os.name == "nt":
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_bytes_durable(path: Path, data: bytes) -> str:
    """새 파일에 쓰고 fsync한 뒤 SHA-256을 돌려준다. 원자성은 호출 쪽 rename이 맡는다."""
    with open(path, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    return hashlib.sha256(data).hexdigest()


def atomic_write_bytes(path: Path, data: bytes) -> str:
    """임시 파일에 쓰고 fsync → os.replace로 교체. 중간에 멈추면 원래 파일이 그대로 남는다."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        digest = write_bytes_durable(tmp, data)
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    fsync_dir(path.parent)
    return digest


def dump_json(obj) -> bytes:
    """저장용 JSON 직렬화. 키 정렬, UTF-8, 줄바꿈 끝. 같은 데이터는 항상 같은 바이트."""
    return (json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")


def atomic_write_json(path: Path, obj) -> str:
    return atomic_write_bytes(path, dump_json(obj))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
