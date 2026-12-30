# PyInstaller 설정. packaging/build.py가 부른다(직접 부르지 않는다).
# 폴더형으로 만든다. LGPL 라이브러리(Qt, FluidSynth, libsndfile)의 DLL을 쓰는 사람이 바꿔 끼울 수 있어야 한다.
import os
from pathlib import Path

ROOT = Path(SPECPATH).parent
STAGE = Path(os.environ["SONARIA_STAGE"])

a = Analysis(
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(ROOT / "src")],
    # 엔진은 이름이 아니라 경로로 불러온다. DLL까지 한 폴더에 두려고 자료로 넣는다
    datas=[(str(STAGE / "resources"), "resources"), (str(STAGE / "native"), "native"), (str(STAGE / "licenses"), "licenses")],
    hiddenimports=["numpy", "soundfile", "keyring.backends.Windows", "sonaria.self_test"],
    excludes=["tkinter", "pytest", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtWebEngineCore", "PySide6.QtNetwork", "PySide6.QtPdf"],
)
# 쓰지 않는 Qt 부품. 번역 파일은 한국어만 남긴다
DROP = ("qt6qml", "qt6quick", "qt6pdf", "qt6virtualkeyboard", "opengl32sw", "qt6network", "qtuiotouchplugin", "qpdf")      # 뒤의 둘은 qt6network와 qt6pdf가 있어야 한다
a.binaries = [b for b in a.binaries if not Path(b[0]).name.lower().startswith(DROP) and "virtualkeyboard" not in b[0].lower()]
a.datas = [d for d in a.datas if "translations" not in Path(d[0]).parts or Path(d[0]).stem.endswith("_ko")]
pyz = PYZ(a.pure)
gui = EXE(pyz, a.scripts, [], exclude_binaries=True, name="sonaria", console=False, upx=False)
cli = EXE(pyz, a.scripts, [], exclude_binaries=True, name="sonaria-cli", console=True, upx=False)      # 점검과 문제 확인용
COLLECT(gui, cli, a.binaries, a.datas, name="SONARIA", upx=False)
