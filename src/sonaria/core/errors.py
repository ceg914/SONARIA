"""오류 형식. 사용자에게 보일 문구는 문자열 리소스 키(`code`)와 매개변수로 만든다."""
from __future__ import annotations

from .strings import tr


class SonariaError(Exception):
    """코드가 있는 오류. str()은 한국어 문구다."""

    def __init__(self, code: str, **params):
        self.code = code
        self.params = params
        super().__init__(code)

    @property
    def message(self) -> str:
        return tr(self.code, **self.params)

    def __str__(self) -> str:  # pragma: no cover - 표시용
        return self.message


class ValidationFailed(SonariaError):
    """명령·요청·모델 검증 실패. `problems`에 (코드, 매개변수) 목록을 담는다."""

    def __init__(self, problems: list[tuple[str, dict]]):
        self.problems = problems
        first_code, first_params = problems[0] if problems else ("error.validation", {})
        super().__init__(first_code, **first_params)

    def messages(self) -> list[str]:
        return [tr(c, **p) for c, p in self.problems]


class StorageError(SonariaError):
    pass


class ProjectLocked(StorageError):
    pass


class SchemaTooNew(StorageError):
    pass
