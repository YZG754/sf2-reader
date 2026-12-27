# PyInstaller 打包配置：在 Windows 上运行
#   pyinstaller packaging/sf2reader.spec --noconfirm
# 产物：dist/SF2Reader/SF2Reader.exe（onedir，方便 Inno Setup 做安装包，
# 也满足 PySide6/Qt 的 LGPL 动态链接要求——Qt 库以独立文件形式随包分发）
import glob
import os

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

# FluidSynth 随包 DLL（CI 下载官方 win10-x64 包解到 packaging/fluidsynth/；
# 本地没有时为空，程序回退纯 Python 合成或系统 FluidSynth）
_fluid_dlls = [(path, ".") for path in
               glob.glob(os.path.join(ROOT, "packaging", "fluidsynth", "*.dll"))]
_fluid_license = os.path.join(ROOT, "packaging", "fluidsynth",
                              "LICENSE-fluidsynth.txt")
_datas = [(os.path.join(ROOT, "packaging", "icon.png"), "."),
          (os.path.join(ROOT, "packaging", "icon.ico"), ".")]
if os.path.isfile(_fluid_license):
    _datas.append((_fluid_license, "."))

a = Analysis(
    [os.path.join(ROOT, "main.py")],
    pathex=[ROOT],
    binaries=_fluid_dlls,
    datas=_datas,
    hiddenimports=["PySide6.QtMultimedia"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
              "PySide6.QtPdf", "PySide6.Qt3DCore"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="SF2Reader",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,          # GUI 程序不带控制台窗口
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=os.path.join(ROOT, "packaging", "icon.ico"),
    manifest=os.path.join(ROOT, "packaging", "app.manifest"),  # Per-Monitor V2 DPI
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="SF2Reader",
)
