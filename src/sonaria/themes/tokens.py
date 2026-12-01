"""테마 토큰 정의, 검증·대체(fallback), WCAG 대비 계산.

- 기본 테마 3종: `resources/themes/*.json`(schema_version 2). 색은 STEP 0.5 확정값을 그대로 쓴다.
- 사용자 테마의 잘못된·누락 토큰은 기준 테마 값으로 대체하고 경고를 남긴다.
- 대비가 모자란 사용자 색은 바꾸지 않고 접근성 경고만 남긴다(MASTER_SPEC 10장).
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
THEME_ID = re.compile(r"^[a-z0-9][a-z0-9_\-]{0,47}$")
MAX_THEME_BYTES = 256 * 1024
BUILTIN_IDS = ("eclipse_cathedral", "lunar_cathedral", "obsidian_crown")
DEFAULT_THEME = "eclipse_cathedral"

COLOR_TOKENS = ("background", "panel", "border_selection", "accent_primary", "accent_secondary", "text_primary",
                "success", "warning", "error", "info", "ai_suggestion",
                "selection_bg", "selection_border", "focus_ring", "interactive_border")
TRACK_TOKENS = ("keys", "strings", "woodwinds", "brass", "music_box", "percussion", "choir", "synth", "ambience",
                "source_audio")

# (전경, 배경, 목표, 역할 문자열 키)
REQUIRED_CONTRAST = [
    ("text_primary", "background", 4.5, "theme.role.text"), ("text_primary", "panel", 4.5, "theme.role.text"),
    ("text_primary", "selection_bg", 4.5, "theme.role.text_on_selection"),
    ("selection_border", "panel", 3.0, "theme.role.selection"), ("selection_border", "background", 3.0, "theme.role.selection"),
    ("selection_border", "selection_bg", 3.0, "theme.role.selection"),
    ("focus_ring", "panel", 3.0, "theme.role.focus"), ("focus_ring", "background", 3.0, "theme.role.focus"),
    ("focus_ring", "selection_bg", 3.0, "theme.role.focus"),
    ("interactive_border", "panel", 3.0, "theme.role.interactive"),
    ("interactive_border", "background", 3.0, "theme.role.interactive"),
]


def _lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def luminance(hex_color: str) -> float:
    r, g, b = (int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def contrast(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def contrast_problems(theme: dict) -> list[dict]:
    c = theme["colors"]
    out = []
    for fg, bg, need, role in REQUIRED_CONTRAST:
        r = contrast(c[fg], c[bg])
        if r < need:
            out.append({"fg": fg, "bg": bg, "ratio": round(r, 2), "target": need, "role_key": role})
    return out


def load_builtin(themes_dir: Path, theme_id: str) -> dict:
    return json.loads((themes_dir / f"{theme_id}.json").read_text(encoding="utf-8"))


def normalize_theme(data: object, base: dict) -> tuple[dict, list[tuple[str, dict]]]:
    """임의 입력을 완전한 테마로. 경고는 (문자열 키, 매개변수) 목록."""
    warns: list[tuple[str, dict]] = []
    if not isinstance(data, dict):
        return copy.deepcopy(base), [("theme.warning.not_object", {})]
    out = copy.deepcopy(base)
    tid = data.get("id", "user_theme")
    if not isinstance(tid, str) or not THEME_ID.match(tid) or tid in BUILTIN_IDS:
        warns.append(("theme.warning.bad_id", {"value": str(tid)[:48]}))
        tid = "user_theme"
    out["id"] = tid
    name = data.get("name", "")
    out["name"] = name[:64] if isinstance(name, str) and name.strip() else tid
    out["is_default"] = False
    out["builtin"] = False
    out["base_id"] = base["id"]
    for group, keys in (("colors", COLOR_TOKENS), ("track_colors", TRACK_TOKENS)):
        src = data.get(group, {})
        if not isinstance(src, dict):
            warns.append(("theme.warning.bad_group", {"group": group}))
            src = {}
        for k, v in src.items():
            if k not in keys:
                warns.append(("theme.warning.unknown_token", {"token": f"{group}.{k}"}))
                continue
            if isinstance(v, str) and HEX.match(v):
                out[group][k] = v.upper()
            else:
                warns.append(("theme.warning.bad_color", {"token": f"{group}.{k}"}))
        for k in keys:
            if k not in src:
                warns.append(("theme.warning.missing_token", {"token": f"{group}.{k}"}))
    for p in contrast_problems(out):
        warns.append(("theme.warning.contrast", {"fg": p["fg"], "bg": p["bg"], "ratio": p["ratio"], "target": p["target"]}))
    return out, warns


def export_payload(theme: dict) -> dict:
    """내보내기 파일 내용(색 토큰과 이름만)."""
    return {"schema_version": 2, "id": theme["id"], "name": theme["name"], "base_id": theme.get("base_id", DEFAULT_THEME),
            "colors": dict(theme["colors"]), "track_colors": dict(theme["track_colors"])}
