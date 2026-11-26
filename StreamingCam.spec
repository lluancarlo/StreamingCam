# PyInstaller build: pyinstaller StreamingCam.spec --distpath publish --workpath build
# Produces one single file: publish/StreamingCam.exe
from PyInstaller.utils.hooks import collect_all

datas = [("models/face_landmarker.task", "models"), ("faces", "faces"), ("accessories", "accessories")]
binaries = []
hiddenimports = ["pygrabber.dshow_graph"]
for package in ("mediapipe", "customtkinter"):
    d, b, h = collect_all(package)
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(["main.py"], datas=datas, binaries=binaries, hiddenimports=hiddenimports)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="StreamingCam", console=False, upx=False)
