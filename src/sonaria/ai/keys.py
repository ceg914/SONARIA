"""API 키. 이번 실행의 메모리 → 환경 변수 → 운영체제 자격 증명 저장소 순서로 찾는다. 프로젝트·설정·로그에는 쓰지 않는다."""
from __future__ import annotations

import logging
import os

from ..core.logging_setup import register_secret

log = logging.getLogger("sonaria.ai")
SERVICE = "SONARIA"


class KeyStore:
    def __init__(self, backend=None):
        self._memory: dict[str, str] = {}
        self._backend = backend

    def _ring(self):
        """쓸 수 있는 저장소. 없으면 None. 암호화하지 않고 파일에 적는 저장소는 쓰지 않는다."""
        if self._backend is not None:
            return self._backend
        try:
            import keyring

            r = keyring.get_keyring()
            return r if getattr(r, "priority", 0) >= 1 and "plaintext" not in type(r).__name__.lower() else None
        except Exception as e:  # noqa: BLE001 - 저장소가 없거나 고장 나도 앱은 돈다
            log.info("자격 증명 저장소를 쓸 수 없음(%s)", type(e).__name__)
            return None

    @property
    def can_save(self) -> bool:
        return self._ring() is not None

    def get(self, provider: str) -> str | None:
        k = self._memory.get(provider) or os.environ.get(f"SONARIA_{provider.upper()}_API_KEY", "").strip()
        if not k and (r := self._ring()) is not None:
            try:
                k = r.get_password(SERVICE, provider)
            except Exception as e:  # noqa: BLE001
                log.info("자격 증명을 읽지 못함(%s)", type(e).__name__)
        if k:
            register_secret(k)
        return k or None

    def set(self, provider: str, key: str, save: bool) -> bool:
        """save면 저장소에 남긴다. 남겼으면 True. 저장하지 못하면 이번 실행에만 쓴다."""
        key = key.strip()
        if not key or not key.isascii() or any(c.isspace() or not c.isprintable() for c in key) or len(key) > 1000:
            raise ValueError("키 형식")
        register_secret(key)
        self._memory[provider] = key
        if save and (r := self._ring()) is not None:
            try:
                r.set_password(SERVICE, provider, key)
                return True
            except Exception as e:  # noqa: BLE001
                log.warning("자격 증명을 저장하지 못함(%s)", type(e).__name__)
        return False

    def clear(self, provider: str) -> None:
        self._memory.pop(provider, None)
        if (r := self._ring()) is not None:
            try:
                r.delete_password(SERVICE, provider)
            except Exception:  # noqa: BLE001 - 저장한 적이 없으면 오류가 난다
                pass
