"""설정 관리자. 사용자 데이터 디렉터리의 settings.json(스키마 버전 있음)을 원자적으로 저장한다.

손상되거나 형식이 맞지 않는 설정 파일은 `settings.json.corrupt-<시각>`으로 옮겨 두고 기본값으로 시작한다(원본 보존).
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .fsutil import atomic_write_json

log = logging.getLogger("sonaria.settings")

SETTINGS_SCHEMA = 1


class RecentProject(BaseModel):
    model_config = ConfigDict(extra="ignore")
    path: str
    name: str = ""
    opened_at: float = 0.0


class AppSettings(BaseModel):
    model_config = ConfigDict(extra="ignore", validate_assignment=True)
    schema_version: int = SETTINGS_SCHEMA
    theme_id: str = "eclipse_cathedral"
    autosave_interval_s: int = Field(default=60, ge=10, le=3600)
    undo_limit: int = Field(default=1000, ge=50, le=100000)
    revisions_keep: int = Field(default=10, ge=2, le=200)
    export_quality: Literal["standard", "high"] = "standard"
    recent_projects: list[RecentProject] = []
    recent_limit: int = Field(default=12, ge=1, le=50)
    shortcut_overrides: dict[str, str] = {}
    window_geometry: str = ""  # base64(QMainWindow.saveGeometry)
    window_state: str = ""     # base64(QMainWindow.saveState)
    splitter_state: str = ""
    last_open_dir: str = ""
    last_workspace: str = ""
    engine_build_dir: str = ""  # 비우면 SONARIA_BUILD 또는 build/native
    show_start_page: bool = True
    # 오디오(STEP 2). 장치는 번호가 아니라 (호스트 API, 이름)으로 기억한다. 장치 이름 ""은 기본 장치, "null"은 가상 장치
    audio_host_api: str = ""
    audio_device: str = ""
    audio_sample_rate: Literal[44100, 48000, 96000] = 48000
    audio_buffer: Literal[64, 128, 256, 512, 1024, 2048] = 256
    metronome: bool = False
    simple_mode: bool = False        # 초보자 모드(STEP 5). 화면에 보이는 조절만 다르다
    count_in_bars: int = Field(default=0, ge=0, le=4)
    last_render_dir: str = ""
    instrument_dirs: list[str] = []  # 악기 파일 검색 경로(STEP 3 라이브러리 관리자 전까지)
    analysis_python: str = ""        # 다성 채보(Basic Pitch)가 깔린 별도 Python 실행 파일(STEP 6). 비우면 쓰지 않는다
    ai_models: dict[str, str] = {}   # 공급자별로 마지막에 쓴 모델 이름(STEP 7). 키는 여기에 두지 않는다
    library_dir: str = ""            # 음원 팩을 설치할 폴더. 비우면 데이터 폴더의 library/packs


class SettingsManager:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.warnings: list[str] = []
        self._lock = threading.Lock()
        self.data = self._load()

    def _load(self) -> AppSettings:
        if not self.path.exists():
            return AppSettings()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("JSON 객체가 아님")
            if raw.get("schema_version", 1) > SETTINGS_SCHEMA:
                raise ValueError(f"더 새로운 설정 스키마 v{raw.get('schema_version')}")
            return AppSettings.model_validate(raw)
        except (OSError, ValueError, ValidationError) as e:
            backup = self.path.with_name(f"{self.path.name}.corrupt-{time.strftime('%Y%m%dT%H%M%S')}")
            try:
                os.replace(self.path, backup)
            except OSError:
                backup = None
            self.warnings.append("settings.warning.corrupt")
            log.warning("설정 파일을 읽지 못해 기본값으로 시작합니다(%s). 원본: %s", type(e).__name__, backup)
            return AppSettings()

    def save(self) -> None:
        with self._lock:
            atomic_write_json(self.path, self.data.model_dump(mode="json"))

    def update(self, **changes) -> None:
        for k, v in changes.items():
            setattr(self.data, k, v)
        self.save()

    def add_recent(self, path: str, name: str) -> None:
        path = str(Path(path))
        items = [r for r in self.data.recent_projects if r.path != path]
        items.insert(0, RecentProject(path=path, name=name, opened_at=time.time()))
        self.data.recent_projects = items[: self.data.recent_limit]
        self.save()

    def remove_recent(self, path: str) -> None:
        self.data.recent_projects = [r for r in self.data.recent_projects if r.path != str(Path(path))]
        self.save()
