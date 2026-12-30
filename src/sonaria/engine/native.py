"""네이티브 엔진(`sonaria_native`, C++20 엔진) 찾기와 연결 상태.

찾는 순서: 설정의 엔진 빌드 경로 → 환경 변수 SONARIA_BUILD → 저장소 build/native → build/win.
(STEP 2에서 제품 모듈 이름을 sonaria_poc → sonaria_native로 바꿨다. sonaria_poc는 STEP 0 회귀 시험용 같은 소스 모듈.)
Windows에서는 SONARIA_DLL_DIRS(예: vcpkg installed\\x64-windows\\bin)를 DLL 검색 경로에 넣는다.
모듈이 없어도 프로그램은 시작하고, 엔진이 필요한 동작만 비활성이 된다.
"""
from __future__ import annotations

import importlib.util
import logging
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

from ..core.paths import find_repo_root

log = logging.getLogger("sonaria.engine")
MODULE = "sonaria_native"


@dataclass
class EngineStatus:
    available: bool
    path: str = ""
    backends: list[str] = field(default_factory=list)
    portaudio: str = ""
    error_key: str = ""
    error_detail: str = ""


def candidate_dirs(configured: str = "") -> list[Path]:
    """경로를 지정했으면(설정 또는 SONARIA_BUILD) 그곳만 찾는다. 지정이 없을 때만 저장소 빌드 디렉터리를 찾는다."""
    out: list[Path] = []
    for p in (configured, os.environ.get("SONARIA_BUILD", "")):
        if p:
            out.append(Path(p))
    if out:
        return out
    frozen = getattr(sys, "_MEIPASS", None)     # 배포 패키지
    if frozen:
        return [Path(frozen) / "native"]
    repo = find_repo_root()
    if repo is not None:
        out += [repo / "build" / "native", repo / "build" / "win"]
    return out


def _find_file(d: Path) -> Path | None:
    if not d.is_dir():
        return None
    for f in sorted(d.iterdir()):
        if f.name.startswith(MODULE + ".") and f.suffix in (".so", ".pyd"):
            return f
    return None


def limit_openmp() -> None:
    """FluidSynth(Ubuntu 등 OpenMP로 빌드한 판)는 처음 쓸 때 OpenMP 작업 스레드를 코어 수만큼 만들고 남겨 둔다.
    SONARIA는 FluidSynth를 단일 코어(synth.cpu-cores=1)로 쓰고 트랙 병렬 처리는 엔진이 하므로 필요 없다.
    라이브러리가 올라가기 전에 지정해야 해서 모듈을 불러오기 전에 부른다(사용자가 정한 값이 있으면 그대로 둔다).
    STEP 2 S2-04b 첫 실행에서 찾음(스레드 4 → 7)."""
    os.environ.setdefault("OMP_NUM_THREADS", "1")


def load(configured: str = ""):
    """(모듈 또는 None, EngineStatus). 같은 프로세스에서 이미 불러온 모듈이 있으면 그것을 쓴다."""
    limit_openmp()
    if os.name == "nt":
        for d in filter(None, os.environ.get("SONARIA_DLL_DIRS", "").split(os.pathsep)):
            if Path(d).is_dir():
                try:
                    os.add_dll_directory(d)
                except OSError:
                    pass
    mod = sys.modules.get(MODULE)
    path = None
    if mod is None:
        for d in candidate_dirs(configured):
            f = _find_file(d)
            if f is None:
                continue
            try:
                spec = importlib.util.spec_from_file_location(MODULE, f)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                sys.modules[MODULE] = mod
                path = f
                break
            except (ImportError, OSError) as e:
                log.warning("엔진 모듈을 불러오지 못함: %s (%s)", f, e)
                return None, EngineStatus(False, str(f), error_key="engine.error.import", error_detail=type(e).__name__)
    else:
        path = Path(getattr(mod, "__file__", "") or "")
    if mod is None:
        return None, EngineStatus(False, error_key="engine.error.not_found")
    try:
        backends = list(mod.available_backends())
        pa = str(mod.portaudio_version()) if hasattr(mod, "portaudio_version") else ""
    except Exception as e:  # noqa: BLE001 - 모듈 이상은 상태로 보고
        return None, EngineStatus(False, str(path), error_key="engine.error.query", error_detail=type(e).__name__)
    return mod, EngineStatus(True, str(path), backends, pa)
