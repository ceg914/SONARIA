"""WAV 하나를 음 하나짜리 악기로 만든다. WAV를 라이브러리 폴더에 복사하고 옆에 SFZ를 쓴다.

복사하는 까닭: SFZ는 경로 안의 '=', '//', '$'를 문법으로 읽어, 사용자 파일을 그 자리에서 가리키면 이름에 따라 열리지 않는다.
원본은 고치지 않는다. 같은 WAV와 기준음이면 전에 만든 것을 그대로 쓴다.
"""
from __future__ import annotations

import os
import shutil
import struct
import uuid
from dataclasses import dataclass
from pathlib import Path

from .index import _sha256
from .scan import ScanError

MAX_WAV = 512 * 1024 * 1024
_CODECS = {(1, 8), (1, 16), (1, 24), (1, 32), (3, 32), (3, 64)}


@dataclass(frozen=True)
class WavInfo:
    channels: int
    sample_rate: int
    frames: int
    root: int | None = None                    # smpl 청크의 기준음. 없으면 None
    loop: tuple[int, int] | None = None        # 양 끝을 포함하는 프레임 번호


def read_wav(path: Path) -> WavInfo:
    path = Path(path)
    if not path.is_file():
        raise ScanError("library.error.not_found", path=str(path))
    size = path.stat().st_size
    if size > MAX_WAV:
        raise ScanError("library.error.wav_too_big", limit=MAX_WAV >> 20)
    fmt = data = smpl = None
    with open(path, "rb") as f:
        head = f.read(12)
        if len(head) < 12 or head[:4] != b"RIFF" or head[8:] != b"WAVE":
            raise ScanError("library.error.not_wav")
        while len(h := f.read(8)) == 8:
            cid, n = struct.unpack("<4sI", h)
            if f.tell() + n > size:
                raise ScanError("library.error.truncated")
            if cid == b"fmt " and n >= 16:
                fmt = f.read(n)
            elif cid == b"smpl" and n >= 36:
                smpl = f.read(n)
            else:
                data = n if cid == b"data" else data
                f.seek(n, 1)
            f.seek(n & 1, 1)
    if fmt is None or data is None:
        raise ScanError("library.error.not_wav")
    tag, ch, sr, _, align, bits = struct.unpack_from("<HHIIHH", fmt)
    if tag == 0xFFFE and len(fmt) >= 26:
        tag = struct.unpack_from("<H", fmt, 24)[0]
    if (tag, bits) not in _CODECS or ch not in (1, 2) or not 8000 <= sr <= 192000 or align != ch * bits // 8:
        raise ScanError("library.error.wav_format", channels=ch, rate=sr, bits=bits)
    frames = data // align
    if frames == 0:
        raise ScanError("library.error.wav_empty")
    root = loop = None
    if smpl:
        root = struct.unpack_from("<I", smpl, 12)[0]
        root = root if root <= 127 else None
        if struct.unpack_from("<I", smpl, 28)[0] and len(smpl) >= 60:
            kind, a, b = struct.unpack_from("<III", smpl, 40)
            loop = (a, b) if kind == 0 and a < b < frames else None
    return WavInfo(ch, sr, frames, root, loop)


def make_instrument(wav: Path, folder: Path, root: int, token=None) -> Path:
    """SFZ의 경로. 만들다 실패하면 폴더를 남기지 않는다."""
    wav, folder = Path(wav), Path(folder)
    info = read_wav(wav)
    if not 0 <= root <= 127:
        raise ValueError(root)
    sha = _sha256(wav, token)
    dst = folder / f"{sha[:24]}-{root}"
    sfz = dst / f"{wav.stem}.sfz"
    if (old := next(iter(sorted(dst.glob("*.sfz"))), None)) is not None and (dst / "sample.wav").is_file():
        return old
    tmp = folder / f".tmp-{uuid.uuid4().hex}"
    tmp.mkdir(parents=True)
    try:
        shutil.copyfile(wav, tmp / "sample.wav")
        if _sha256(tmp / "sample.wav", token) != sha:   # 복사하는 동안 바뀐 파일
            raise ScanError("library.error.truncated")
        loop = f"loop_mode=loop_continuous loop_start={info.loop[0]} loop_end={info.loop[1]}" if info.loop else "loop_mode=no_loop"
        (tmp / sfz.name).write_text(f"<region> sample=sample.wav pitch_keycenter={root} lokey=0 hikey=127 ampeg_release=0.1 {loop}\n",
                                    encoding="utf-8", newline="\n")
        if dst.exists():                                # 파일이 빠진 예전 폴더
            shutil.rmtree(dst)
        os.replace(tmp, dst)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return sfz
