"""한국어 UI 문자열(중앙 리소스). `resources/strings/ko/*.json`의 "strings"를 합친다.

UI 코드는 문자열을 직접 쓰지 않고 `tr("키", 매개변수=...)`로 가져온다. 없는 키는 키 자체를 돌려주고 기록한다
(시험 S1-10b가 0건을 확인한다).
"""
from __future__ import annotations

import json
import logging
import threading
from pathlib import Path

log = logging.getLogger("sonaria.strings")

_lock = threading.Lock()
_table: dict[str, str] = {}
_missing: set[str] = set()
_loaded_from: Path | None = None


def load(resources: Path, files: tuple[str, ...] = ("app.json",)) -> dict[str, str]:
    global _loaded_from
    table: dict[str, str] = {}
    for name in files:
        data = json.loads((resources / "strings" / "ko" / name).read_text(encoding="utf-8"))
        if data.get("locale") != "ko":
            raise ValueError(f"문자열 파일 locale이 ko가 아닙니다: {name}")
        dup = set(table) & set(data["strings"])
        if dup:
            raise ValueError(f"문자열 키 중복: {sorted(dup)[:5]}")
        table.update(data["strings"])
    with _lock:
        _table.clear()
        _table.update(table)
        _missing.clear()
        _loaded_from = resources
    return table


def ensure_loaded() -> None:
    if not _table:
        from .paths import find_resources_dir

        load(find_resources_dir())


def tr(key: str, **params) -> str:
    ensure_loaded()
    s = _table.get(key)
    if s is None:
        with _lock:
            if key not in _missing:
                _missing.add(key)
                log.warning("문자열 키 없음: %s", key)
        return key
    if params:
        try:
            return s.format(**params)
        except (KeyError, IndexError, ValueError):
            log.warning("문자열 매개변수 오류: %s %s", key, sorted(params))
            return s
    return s


def has(key: str) -> bool:
    ensure_loaded()
    return key in _table


def missing_keys() -> set[str]:
    return set(_missing)


def all_keys() -> set[str]:
    ensure_loaded()
    return set(_table)
