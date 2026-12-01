#!/usr/bin/env python3
"""PortAudio 버전, 호스트 API별 출력 장치 목록을 JSON으로 출력한다(Windows/Linux 공용)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "prototypes" / "step0" / "python"))
import step0_common as C  # noqa: E402

fc = C.load_engine_module()
devs = fc.list_devices()
print(json.dumps({"portaudio": fc.portaudio_version(), "backends": fc.available_backends(),
                  "host_apis": sorted({d["host_api"] for d in devs}), "devices": devs}, ensure_ascii=False, indent=1))
