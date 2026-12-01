"""테마 관리자: 기본·사용자 테마 목록, 만들기·편집·저장·삭제·가져오기·내보내기, 현재 테마.

Qt와 무관하다. 적용(QSS·사용자 그리기 색)은 `sonaria.ui.theme_apply`가 맡는다.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from ..core.fsutil import atomic_write_json
from .tokens import (BUILTIN_IDS, DEFAULT_THEME, MAX_THEME_BYTES, THEME_ID, export_payload, load_builtin,
                     normalize_theme)

log = logging.getLogger("sonaria.themes")


class ThemeError(ValueError):
    def __init__(self, code: str, **params):
        super().__init__(code)
        self.code = code
        self.params = params


class ThemeManager:
    def __init__(self, builtin_dir: Path, user_dir: Path):
        self.builtin_dir = Path(builtin_dir)
        self.user_dir = Path(user_dir)
        self.user_dir.mkdir(parents=True, exist_ok=True)
        self.builtin: dict[str, dict] = {}
        for tid in BUILTIN_IDS:
            t = load_builtin(self.builtin_dir, tid)
            t["builtin"] = True
            self.builtin[tid] = t
        self.user: dict[str, dict] = {}
        self.load_warnings: dict[str, list] = {}
        self.reload_user()

    # ---- 목록
    def reload_user(self) -> None:
        self.user.clear()
        for p in sorted(self.user_dir.glob("*.json")):
            try:
                t, warns = self._read_file(p)
            except ThemeError as e:
                self.load_warnings[p.name] = [(e.code, e.params)]
                continue
            self.user[t["id"]] = t
            self.load_warnings[t["id"]] = warns

    def ids(self) -> list[str]:
        return list(BUILTIN_IDS) + sorted(self.user)

    def get(self, theme_id: str) -> dict:
        if theme_id in self.builtin:
            return self.builtin[theme_id]
        if theme_id in self.user:
            return self.user[theme_id]
        return self.builtin[DEFAULT_THEME]

    def is_builtin(self, theme_id: str) -> bool:
        return theme_id in self.builtin

    # ---- 파일
    def _read_file(self, path: Path) -> tuple[dict, list]:
        try:
            size = path.stat().st_size
        except OSError:
            raise ThemeError("theme.error.read") from None
        if size > MAX_THEME_BYTES:
            raise ThemeError("theme.error.too_large", limit_kb=MAX_THEME_BYTES // 1024)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            raise ThemeError("theme.error.bad_json") from None
        base_id = data.get("base_id") if isinstance(data, dict) else None
        base = self.builtin.get(base_id if isinstance(base_id, str) else "", self.builtin[DEFAULT_THEME])
        return normalize_theme(data, base)

    # ---- 만들기·편집
    def create_from(self, base_id: str, new_id: str, name: str) -> dict:
        if not THEME_ID.match(new_id) or new_id in BUILTIN_IDS or new_id in self.user:
            raise ThemeError("theme.error.bad_id", value=new_id)
        base = self.get(base_id)
        data = export_payload(base)
        data.update(id=new_id, name=name, base_id=base_id if base_id in BUILTIN_IDS else base.get("base_id", DEFAULT_THEME))
        t, warns = normalize_theme(data, self.builtin[data["base_id"]])
        self.save_user(t)
        return t

    def save_user(self, theme: dict) -> list:
        if theme["id"] in BUILTIN_IDS:
            raise ThemeError("theme.error.builtin_readonly")
        t, warns = normalize_theme(export_payload(theme), self.builtin[theme.get("base_id", DEFAULT_THEME)])
        atomic_write_json(self.user_dir / f"{t['id']}.json", export_payload(t))
        self.user[t["id"]] = t
        self.load_warnings[t["id"]] = warns
        return warns

    def set_color(self, theme_id: str, group: str, token: str, value: str) -> list:
        if theme_id in BUILTIN_IDS:
            raise ThemeError("theme.error.builtin_readonly")
        t = json.loads(json.dumps(self.user[theme_id]))
        t[group][token] = value
        return self.save_user(t)

    def delete_user(self, theme_id: str) -> None:
        if theme_id in BUILTIN_IDS:
            raise ThemeError("theme.error.builtin_readonly")
        (self.user_dir / f"{theme_id}.json").unlink(missing_ok=True)
        self.user.pop(theme_id, None)

    # ---- 가져오기·내보내기
    def import_file(self, path: Path) -> tuple[dict, list]:
        t, warns = self._read_file(Path(path))
        if t["id"] in self.user or t["id"] in BUILTIN_IDS:  # 같은 ID가 있으면 번호를 붙인다(덮어쓰지 않음)
            base = t["id"][:40]
            n = 2
            while f"{base}-{n}" in self.user:
                n += 1
            t["id"] = f"{base}-{n}"
        self.save_user(t)
        return t, warns

    def export_file(self, theme_id: str, path: Path) -> None:
        atomic_write_json(Path(path), export_payload(self.get(theme_id)))
