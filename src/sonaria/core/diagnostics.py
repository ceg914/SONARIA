"""진단 정보 수집과 처리되지 않은 예외 기록. 출력은 민감 정보 가리기를 거친다."""
from __future__ import annotations

import json
import logging
import platform
import sys
import time
import traceback
from pathlib import Path

from .. import __version__
from .logging_setup import mask

log = logging.getLogger("sonaria.diagnostics")


def collect(paths=None, engine_status=None, fonts=None, settings_warnings=None, extra: dict | None = None) -> dict:
    info: dict = {"app_version": __version__, "python": sys.version.split()[0], "platform": platform.platform(),
                  "machine": platform.machine(), "time": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    try:
        import PySide6
        from PySide6.QtCore import qVersion

        info["pyside6"] = PySide6.__version__
        info["qt"] = qVersion()
    except Exception:  # noqa: BLE001
        info["pyside6"] = "없음"
    try:
        import pydantic

        info["pydantic"] = pydantic.VERSION
    except Exception:  # noqa: BLE001
        pass
    if paths is not None:
        info["paths"] = {"resources": str(paths.resources), "data": str(paths.data), "dev_mode": paths.dev_mode}
    if engine_status is not None:
        info["engine"] = {"available": engine_status.available, "path": engine_status.path,
                          "backends": engine_status.backends, "portaudio": engine_status.portaudio,
                          "error": engine_status.error_key}
    if fonts is not None:
        info["fonts"] = {"ui": fonts.ui_family, "mono": fonts.mono_family, "display": fonts.display_family,
                         "missing": fonts.missing, "loaded": len(fonts.loaded_files)}
    if settings_warnings:
        info["settings_warnings"] = list(settings_warnings)
    if extra:
        info.update(extra)
    return info


def as_text(info: dict) -> str:
    return mask(json.dumps(info, ensure_ascii=False, indent=2))


def write_crash_report(crash_dir: Path, exc_type, exc, tb, extra: dict | None = None) -> Path:
    crash_dir.mkdir(parents=True, exist_ok=True)
    path = crash_dir / f"crash-{time.strftime('%Y%m%dT%H%M%S')}.txt"
    body = "".join(traceback.format_exception(exc_type, exc, tb))
    path.write_text(mask(body + "\n" + json.dumps(extra or {}, ensure_ascii=False, indent=1)), encoding="utf-8")
    return path
