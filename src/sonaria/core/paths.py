"""리소스·사용자 데이터 경로 관리.

- 리소스(테마, 문자열, 글꼴): 저장소의 `resources/`(개발·소스 실행) 또는 패키지 옆 `resources/`(배포).
- 사용자 데이터: 일반 모드는 운영체제 위치(Windows `%APPDATA%\\SONARIA`, Linux `~/.local/share/sonaria`),
  개발 모드는 저장소의 `.sonaria-dev/`. `SONARIA_DATA_DIR` 환경 변수나 `--data-dir`이 있으면 그것을 쓴다.
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parents[1]


def find_repo_root() -> Path | None:
    """소스 트리에서 실행 중이면 저장소 루트(pyproject.toml과 resources/가 있는 곳)."""
    p = PACKAGE_DIR
    for cand in (p.parents[1], p.parents[0]):  # src/sonaria → 저장소, 또는 sonaria/ 바로 위
        if (cand / "resources" / "themes").is_dir() and (cand / "pyproject.toml").is_file():
            return cand
    return None


def find_resources_dir() -> Path:
    env = os.environ.get("SONARIA_RESOURCES")
    if env and Path(env).is_dir():
        return Path(env)
    frozen = getattr(sys, "_MEIPASS", None)  # 배포 패키지(STEP 12)
    if frozen and (Path(frozen) / "resources").is_dir():
        return Path(frozen) / "resources"
    repo = find_repo_root()
    if repo is not None:
        return repo / "resources"
    local = PACKAGE_DIR / "resources"
    if local.is_dir():
        return local
    raise FileNotFoundError("resources 디렉터리를 찾을 수 없습니다")


def _platform_data_dir() -> Path:
    if os.name == "nt":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / "SONARIA"
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "sonaria"


@dataclass(frozen=True)
class AppPaths:
    resources: Path
    data: Path
    dev_mode: bool

    @property
    def settings_file(self) -> Path:
        return self.data / "settings.json"

    @property
    def logs(self) -> Path:
        return self.data / "logs"

    @property
    def user_themes(self) -> Path:
        return self.data / "themes"

    @property
    def crash_reports(self) -> Path:
        return self.data / "crash"

    @property
    def fonts(self) -> Path:
        return self.resources / "fonts"

    def ensure(self) -> "AppPaths":
        for d in (self.data, self.logs, self.user_themes, self.crash_reports):
            d.mkdir(parents=True, exist_ok=True)
        return self

    @staticmethod
    def resolve(dev_mode: bool, data_dir: str | os.PathLike | None = None) -> "AppPaths":
        res = find_resources_dir()
        if data_dir:
            data = Path(data_dir)
        elif os.environ.get("SONARIA_DATA_DIR"):
            data = Path(os.environ["SONARIA_DATA_DIR"])
        elif dev_mode and find_repo_root() is not None:
            data = find_repo_root() / ".sonaria-dev"
        else:
            data = _platform_data_dir()
        return AppPaths(resources=res, data=data.resolve(), dev_mode=dev_mode)
