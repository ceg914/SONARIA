"""표준 MIDI 파일(SMF 0·1) 바이트 읽기와 쓰기. 프로젝트 모델을 모른다.

Mido를 쓰지 않고 직접 읽는 이유: 손상된 자리를 알리면서 그 앞까지 살려야 하고, 음 10만 개를 읽는 동안 GIL을 양보해야 한다
(AD 참고). 시험에서는 Mido로 서로 대조한다.

손상 규칙: 머리가 잘못되면 거절한다. 트랙 안이 깨졌거나 잘렸으면 그 자리에서 그 트랙 읽기를 멈추고 damaged에 적는다.
"""
from __future__ import annotations

import struct
import time
from dataclasses import dataclass, field

from ..core.errors import SonariaError

MAX_BYTES = 64 * 1024 * 1024
MAX_VLQ = 0x0FFFFFFF
_DATA_LEN = {0x8: 2, 0x9: 2, 0xA: 2, 0xB: 2, 0xC: 1, 0xD: 1, 0xE: 2}


class SmfError(SonariaError):
    pass


@dataclass
class SmfTrack:
    """events: (tick, status, d1, d2). 메타는 (tick, 0xFF, 종류, bytes), 시스템 전용은 (tick, 0xF0, 0, bytes)."""
    events: list[tuple] = field(default_factory=list)
    end_tick: int = 0


@dataclass
class SmfFile:
    format: int
    division: int                       # 4분음표당 tick. SMPTE이면 0
    smpte: tuple[int, int] | None       # (초당 프레임: 24·25·29·30, 프레임당 tick)
    tracks: list[SmfTrack]
    damaged: list[tuple[int, int]] = field(default_factory=list)  # (트랙 번호 1부터, 파일 안 바이트 위치)
    missing_tracks: int = 0


class _Bad(Exception):
    pass


def _vlq(b: bytes, i: int, end: int) -> tuple[int, int]:
    v = 0
    for _ in range(4):
        if i >= end:
            raise _Bad
        c = b[i]
        i += 1
        v = v << 7 | c & 0x7F
        if c < 0x80:
            return v, i
    raise _Bad


def _track(b: bytes, i: int, end: int, out: SmfTrack) -> int | None:
    """i~end의 트랙을 읽는다. 손상되면 그 이벤트의 위치를, 아니면 None을 돌려준다."""
    tick, status, evs, k = 0, 0, out.events, 0
    while i < end:
        at = i
        try:
            d, i = _vlq(b, i, end)
            if i >= end:
                return at
            s = b[i]
            if s >= 0x80:
                i += 1
            else:
                s = status            # 러닝 상태
                if not s:
                    return at
            t = tick + d
            if s < 0xF0:
                n = _DATA_LEN[s >> 4]
                if i + n > end or b[i] > 127 or (n == 2 and b[i + 1] > 127):
                    return at
                evs.append((t, s, b[i], b[i + 1] if n == 2 else 0))
                i += n
                status = s
            elif s == 0xFF:
                if i >= end:
                    return at
                kind = b[i]
                n, i = _vlq(b, i + 1, end)
                if i + n > end:
                    return at
                if kind == 0x2F:
                    out.end_tick = t
                    return None
                evs.append((t, 0xFF, kind, b[i:i + n]))
                i += n
            elif s in (0xF0, 0xF7):
                n, i = _vlq(b, i, end)
                if i + n > end:
                    return at
                evs.append((t, 0xF0, 0, b[i:i + n]))
                i += n
            else:
                return at             # 파일에 올 수 없는 실시간 메시지
            tick = out.end_tick = t
        except _Bad:
            return at
        k += 1
        if k % 1024 == 0:
            time.sleep(0.0002)        # GUI에 GIL을 양보한다
    return None                       # 끝 표시(FF 2F)가 없어도 길이가 맞으면 받아들인다


def read_smf(data: bytes) -> SmfFile:
    if len(data) > MAX_BYTES:
        raise SmfError("error.midi.too_big", limit=MAX_BYTES // 1048576)
    if data[:4] == b"RIFF" and data[8:12] == b"RMID":
        p = data.find(b"MThd")
        data = data[p:] if p >= 0 else b""
    if data[:4] != b"MThd":
        raise SmfError("error.midi.not_midi")
    if len(data) < 14:
        raise SmfError("error.midi.header")
    n, fmt, count, div = struct.unpack(">IHHH", data[4:14])
    if n < 6 or fmt > 2:
        raise SmfError("error.midi.header")
    if fmt == 2:
        raise SmfError("error.midi.format2")
    smpte = None
    if div & 0x8000:
        fps, res = 256 - (div >> 8), div & 0xFF
        if fps not in (24, 25, 29, 30) or not res:
            raise SmfError("error.midi.header")
        smpte, div = (fps, res), 0
    elif div == 0:
        raise SmfError("error.midi.header")
    f = SmfFile(fmt, div, smpte, [])
    i = 8 + n
    while i + 8 <= len(data) and len(f.tracks) < count:
        tag, n = data[i:i + 4], int.from_bytes(data[i + 4:i + 8], "big")
        i += 8
        if tag == b"MTrk":
            t = SmfTrack()
            f.tracks.append(t)
            bad = _track(data, i, min(i + n, len(data)), t)
            if bad is None and i + n > len(data):
                bad = len(data)
            if bad is not None:
                f.damaged.append((len(f.tracks), bad))
        i += n
    f.missing_tracks = count - len(f.tracks)
    return f


# ---------------------------------------------------------------- 쓰기
def _put_vlq(out: bytearray, v: int) -> None:
    if not 0 <= v <= MAX_VLQ:
        raise SmfError("error.midi.too_long")
    if v < 0x80:
        out.append(v)
        return
    parts = [v & 0x7F]
    while v := v >> 7:
        parts.append(v & 0x7F | 0x80)
    out += bytes(reversed(parts))


def meta(kind: int, data: bytes) -> bytes:
    out = bytearray((0xFF, kind))
    _put_vlq(out, len(data))
    return bytes(out + data)


def write_smf(tracks: list[list[tuple[int, bytes]]], division: int) -> bytes:
    """형식 1. tracks는 트랙마다 (tick, 메시지 바이트) 목록이고 tick 순서로 정렬돼 있어야 한다."""
    out = bytearray(b"MThd" + struct.pack(">IHHH", 6, 1, len(tracks), division))
    for evs in tracks:
        body, last = bytearray(), 0
        for k, (t, msg) in enumerate(evs):
            _put_vlq(body, t - last)
            body += msg
            last = t
            if k % 1024 == 1023:
                time.sleep(0.0002)
        body += b"\x00\xff\x2f\x00"
        out += b"MTrk" + struct.pack(">I", len(body)) + body
    return bytes(out)
