"""STEP 0 pytest 공통 설정. 음원이 없으면 해당 시험은 skip되고 결과 파일에 BLOCKED로 남긴다."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "prototypes" / "step0" / "python"))

import step0_common as C  # noqa: E402


@pytest.fixture(scope="session")
def fc():
    try:
        return C.load_engine_module()
    except ImportError as e:  # 빌드되지 않음
        pytest.skip(f"sonaria_poc 모듈을 불러올 수 없습니다: {e}")


def require(path: Path, test_id: str, what: str):
    if not Path(path).is_file():
        C.record(test_id, "BLOCKED", {"reason": f"{what} 파일 없음: {path}"})
        pytest.skip(f"{what} 없음: {path}")
