#!/usr/bin/env python3
"""시험용 합성 악기(사인파)를 만든다: SF2(FluidSynth) 1개, SFZ + WAV(sfizz·liquidsfz) 1개.

음원 파일을 받을 수 없는 CI(Windows·Linux)에서도 FluidSynth·sfizz 경로(로딩, 렌더, 할당 계측, 공유 메모리)를
돌리기 위한 것이다. 소리는 루프된 사인파(약 440 Hz, A4 기준)이고 릴리스는 0.25초다. 실제 악기 결과로 쓰지 않는다.
만든 파일은 커밋하지 않는다(.gitignore의 *.sf2·*.wav).

  python tools/make_test_instruments.py <출력 디렉터리>
"""
from __future__ import annotations

import math
import struct
import sys
from pathlib import Path

SR = 48000
PERIOD = 109                    # 48000 / 109 ≈ 440.37 Hz(A4보다 약 1.5 cent 높음)
FRAMES = PERIOD * 400
LOOP_START = PERIOD * 10
AMP = 0.5


def _chunk(cid: bytes, data: bytes) -> bytes:
    pad = b"\0" if len(data) % 2 else b""
    return cid + struct.pack("<I", len(data)) + data + pad


def _list(kind: bytes, *chunks: bytes) -> bytes:
    body = kind + b"".join(chunks)
    return b"LIST" + struct.pack("<I", len(body)) + body


def _name(s: str, n: int = 20) -> bytes:
    return s.encode("ascii")[: n - 1].ljust(n, b"\0")


def sine_pcm16() -> bytes:
    vals = [int(round(AMP * 32767 * math.sin(2 * math.pi * i / PERIOD))) for i in range(FRAMES)]
    return struct.pack(f"<{FRAMES}h", *vals)


def make_sf2(path: Path) -> None:
    pcm = sine_pcm16() + b"\0" * (46 * 2)  # 표본 뒤 46개 0(SF2 2.01 규칙)
    info = _list(b"INFO", _chunk(b"ifil", struct.pack("<HH", 2, 1)), _chunk(b"isng", b"EMU8000\0"),
                 _chunk(b"INAM", b"SONARIA test sine\0"))
    sdta = _list(b"sdta", _chunk(b"smpl", pcm))
    phdr = (_name("Sine") + struct.pack("<HHHIII", 0, 0, 0, 0, 0, 0)
            + _name("EOP") + struct.pack("<HHHIII", 0, 0, 1, 0, 0, 0))
    pbag = struct.pack("<HH", 0, 0) + struct.pack("<HH", 1, 0)
    pmod = b"\0" * 10
    pgen = struct.pack("<Hh", 41, 0) + struct.pack("<Hh", 0, 0)            # instrument 0
    inst = _name("Sine") + struct.pack("<H", 0) + _name("EOI") + struct.pack("<H", 1)
    igens = [struct.pack("<HBB", 43, 0, 127),       # keyRange 0-127(반드시 첫 생성기)
             struct.pack("<Hh", 38, -2400),         # releaseVolEnv: 2^(-2400/1200) = 0.25초
             struct.pack("<Hh", 54, 1),             # sampleModes: 계속 루프
             struct.pack("<Hh", 53, 0)]             # sampleID(마지막)
    ibag = struct.pack("<HH", 0, 0) + struct.pack("<HH", len(igens), 0)
    imod = b"\0" * 10
    igen = b"".join(igens) + struct.pack("<Hh", 0, 0)
    shdr = (_name("sine") + struct.pack("<IIIIIBbHH", 0, FRAMES, LOOP_START, FRAMES, SR, 69, 2, 0, 1)
            + _name("EOS") + struct.pack("<IIIIIBbHH", 0, 0, 0, 0, 0, 0, 0, 0, 0))
    pdta = _list(b"pdta", _chunk(b"phdr", phdr), _chunk(b"pbag", pbag), _chunk(b"pmod", pmod), _chunk(b"pgen", pgen),
                 _chunk(b"inst", inst), _chunk(b"ibag", ibag), _chunk(b"imod", imod), _chunk(b"igen", igen),
                 _chunk(b"shdr", shdr))
    body = b"sfbk" + info + sdta + pdta
    path.write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)


def make_wav(path: Path) -> None:
    pcm = sine_pcm16()
    fmt = struct.pack("<HHIIHH", 1, 1, SR, SR * 2, 2, 16)
    body = b"WAVE" + _chunk(b"fmt ", fmt) + _chunk(b"data", pcm)
    path.write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)


def make_sfz(path: Path, wav_name: str) -> None:
    path.write_text("// SONARIA 시험용 합성 사인파(커밋하지 않음)\n"
                    f"<region> sample={wav_name} pitch_keycenter=69 tune=-2 loop_mode=loop_continuous "
                    f"loop_start={LOOP_START} loop_end={FRAMES - 1} ampeg_release=0.25\n", encoding="utf-8")


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("artifacts/step2/test_instruments")
    out.mkdir(parents=True, exist_ok=True)
    make_sf2(out / "sonaria_test_sine.sf2")
    make_wav(out / "sonaria_test_sine.wav")
    make_sfz(out / "sonaria_test_sine.sfz", "sonaria_test_sine.wav")
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
