"""로그 설정과 민감 정보 가리기. API 키 형태의 문자열과 사용자 홈 경로를 기록 전에 바꾼다."""
from __future__ import annotations

import logging
import logging.handlers
import re
from pathlib import Path

_KEY_PATTERNS = [
    re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"sk-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"AIza[0-9A-Za-z_\-]{20,}"),
    re.compile(r"(?i)(api[_-]?key|authorization|x-goog-api-key)(\s*[:=]\s*)(\"?)(?:(?:Bearer|Basic|Token)\s+)?[^\s\"',]+"),
]
_secrets: set[str] = set()


def register_secret(value: str) -> None:
    """이 실행에서 쓴 키. 형태를 모르는 키도 로그에서 가린다. 값은 메모리에만 있다."""
    if len(value) >= 6:
        _secrets.add(value)


def mask(text: str) -> str:
    out = text
    for v in _secrets:
        out = out.replace(v, "[가린 키]")
    for p in _KEY_PATTERNS[:3]:
        out = p.sub("[가린 키]", out)
    out = _KEY_PATTERNS[3].sub(lambda m: f"{m.group(1)}{m.group(2)}{m.group(3)}[가린 값]", out)
    home = str(Path.home())
    if home and len(home) > 1:
        out = out.replace(home, "~")
    return out


class MaskingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:  # noqa: BLE001 - 형식 오류여도 기록은 남긴다
            msg = str(record.msg)
        record.msg = mask(msg)
        record.args = ()
        return True


def setup_logging(log_dir: Path, dev_mode: bool) -> Path:
    log_dir.mkdir(parents=True, exist_ok=True)
    path = log_dir / "sonaria.log"
    root = logging.getLogger("sonaria")
    root.setLevel(logging.DEBUG if dev_mode else logging.INFO)
    for h in list(root.handlers):
        root.removeHandler(h)
        h.close()
    fh = logging.handlers.RotatingFileHandler(path, maxBytes=2_000_000, backupCount=5, encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s [%(threadName)s] %(message)s"))
    fh.addFilter(MaskingFilter())
    root.addHandler(fh)
    if dev_mode:
        sh = logging.StreamHandler()
        sh.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
        sh.addFilter(MaskingFilter())
        root.addHandler(sh)
    root.propagate = False
    return path
