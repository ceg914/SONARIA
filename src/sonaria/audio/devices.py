"""오디오 장치 선택과 설정 검증(엔진 호출 없이 시험할 수 있는 규칙).

- 허용 값: 샘플레이트 44.1/48/96 kHz, 버퍼 64~2048(2의 거듭제곱). 기본 48 kHz / 256.
- 기본 장치: Windows는 WASAPI 기본 출력 → DirectSound → MME 순서(WDM-KS는 기본으로 고르지 않음).
  다른 OS는 PortAudio 기본 출력.
- 저장한 장치는 번호가 아니라 (호스트 API 이름, 장치 이름)으로 다시 찾는다(번호는 장치를 꽂고 뺄 때 바뀐다).
"""
from __future__ import annotations

import sys
from dataclasses import dataclass

ALLOWED_RATES = (44100, 48000, 96000)
ALLOWED_BUFFERS = (64, 128, 256, 512, 1024, 2048)
DEFAULT_RATE = 48000
DEFAULT_BUFFER = 256
NULL_DEVICE = "null"  # 실제 장치 없이 벽시계로 도는 가상 장치(시험·장치 없는 환경)

# PortAudio PaHostApiTypeId
PA_DIRECTSOUND, PA_MME, PA_ASIO, PA_WDMKS, PA_WASAPI = 1, 2, 3, 11, 13
WINDOWS_PREFERENCE = (PA_WASAPI, PA_DIRECTSOUND, PA_MME)


@dataclass(frozen=True)
class DeviceChoice:
    index: int              # PortAudio 장치 번호(-1 = 기본, null이면 의미 없음)
    name: str
    host_api: str
    null: bool = False


class SettingsRejected(ValueError):
    """지원하지 않는 설정. key는 문자열 키, params는 치환 값(대안 포함)."""

    def __init__(self, key: str, **params):
        super().__init__(key)
        self.key = key
        self.params = params


def _nearest(value: int, allowed: tuple[int, ...]) -> int:
    return min(allowed, key=lambda a: (abs(a - value), a))


def validate(sample_rate: int, buffer_frames: int) -> None:
    """범위 밖이면 SettingsRejected(가장 가까운 허용 값을 대안으로)."""
    if sample_rate not in ALLOWED_RATES:
        raise SettingsRejected("audio.reject.rate", value=sample_rate, suggestion=_nearest(int(sample_rate), ALLOWED_RATES),
                               allowed=", ".join(str(r) for r in ALLOWED_RATES))
    if buffer_frames not in ALLOWED_BUFFERS:
        raise SettingsRejected("audio.reject.buffer", value=buffer_frames,
                               suggestion=_nearest(int(buffer_frames), ALLOWED_BUFFERS),
                               allowed=", ".join(str(b) for b in ALLOWED_BUFFERS))


def check_formats(probe: list[dict], sample_rate: int) -> None:
    """probe_formats 결과로 장치가 해당 샘플레이트를 지원하는지 확인한다. 아니면 지원되는 대안을 함께 알린다."""
    by_rate = {int(round(p["sample_rate"])): p for p in probe}
    p = by_rate.get(int(sample_rate))
    if p is None or p["supported"]:
        return
    ok = [r for r in ALLOWED_RATES if by_rate.get(r, {}).get("supported")]
    raise SettingsRejected("audio.reject.device_format", value=sample_rate, error=p.get("error", ""),
                           suggestion=(_nearest(int(sample_rate), tuple(ok)) if ok else 0),
                           allowed=", ".join(str(r) for r in ok) if ok else "-")


def choose_default(devices: list[dict], host_apis: list[dict], platform: str | None = None) -> DeviceChoice | None:
    """장치 목록에서 기본 출력 장치를 고른다. 출력 장치가 하나도 없으면 None."""
    platform = platform or sys.platform
    outs = [d for d in devices if d.get("max_output_channels", 0) >= 2]
    if not outs:
        return None
    if platform.startswith("win"):
        apis = {h["type"]: h for h in host_apis}
        for t in WINDOWS_PREFERENCE:
            h = apis.get(t)
            if not h or h.get("default_output_device", -1) < 0:
                continue
            d = next((x for x in outs if x["index"] == h["default_output_device"]), None)
            if d is not None:
                return DeviceChoice(d["index"], d["name"], d["host_api"])
        cand = [d for d in outs if d.get("host_api_type") != PA_WDMKS]
        if cand:
            d = cand[0]
            return DeviceChoice(d["index"], d["name"], d["host_api"])
    d = next((x for x in outs if x.get("is_default_output")), outs[0])
    return DeviceChoice(d["index"], d["name"], d["host_api"])


def find_saved(devices: list[dict], host_api: str, name: str) -> DeviceChoice | None:
    for d in devices:
        if d.get("host_api") == host_api and d.get("name") == name and d.get("max_output_channels", 0) >= 2:
            return DeviceChoice(d["index"], d["name"], d["host_api"])
    return None


def select(devices: list[dict], host_apis: list[dict], saved_host: str, saved_name: str,
           platform: str | None = None) -> tuple[DeviceChoice, str]:
    """(선택, 알림 키). 저장한 장치가 null이면 null, 저장한 장치가 없으면 기본 장치 + 알림,
    출력 장치가 하나도 없으면 null 장치 + 알림."""
    if saved_name == NULL_DEVICE:
        return DeviceChoice(-1, NULL_DEVICE, "", True), ""
    if saved_name:
        c = find_saved(devices, saved_host, saved_name)
        if c is not None:
            return c, ""
    c = choose_default(devices, host_apis, platform)
    if c is None:
        return DeviceChoice(-1, NULL_DEVICE, "", True), "audio.notice.no_device"
    return c, ("audio.notice.saved_missing" if saved_name else "")


def host_label(stats: dict | None) -> str:
    """화면에 보일 호스트 API 이름. 가상 장치처럼 호스트 API가 없으면 "-"(상태 표시줄·설정 대화 상자 공통, S2-05c)."""
    host = str((stats or {}).get("host_api", "") or "")
    return "-" if host in ("", "none") else host
