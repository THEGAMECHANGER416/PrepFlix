# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec for PrepFlix.

Builds a onedir bundle: `dist/PrepFlix/PrepFlix.exe` plus its dependencies in the same
folder. Onedir starts instantly, whereas onefile would re-extract roughly 250MB of bundled
FFmpeg on every launch. Set ONEFILE below if a single portable file matters more than
startup time.

Run `build.ps1` rather than invoking this directly - it stages the FFmpeg binaries first.
"""

from pathlib import Path

ONEFILE = False

ROOT = Path(SPECPATH)
VENDOR = ROOT / "vendor" / "ffmpeg"
RESOURCES = ROOT / "src" / "prepflix" / "resources"

# Bundled binaries land in an `ffmpeg/` subfolder, which is where locator.py looks first.
binaries = [(str(exe), "ffmpeg") for exe in VENDOR.glob("*.exe")]

# Staged where assets.resource_dir() looks when frozen.
datas = [(str(RESOURCES), "prepflix/resources")] if RESOURCES.is_dir() else []

icon_file = RESOURCES / "prepflix.ico"
icon = str(icon_file) if icon_file.is_file() else None

# PySide6 pulls in far more than this app uses; excluding the rest halves the bundle.
excludes = [
    "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuick3D", "PySide6.QtQuickWidgets",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebChannel",
    "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.QtCharts", "PySide6.QtDataVisualization",
    "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets", "PySide6.QtBluetooth",
    "PySide6.QtNetworkAuth", "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtSql",
    "PySide6.QtTest", "PySide6.QtDesigner", "PySide6.QtHelp", "PySide6.QtSerialPort",
    "tkinter", "unittest", "pydoc_data", "pytest", "numpy", "matplotlib",
    # Dev-only tooling. pydantic ships a mypy plugin, which drags the whole of mypy -
    # a hundred-odd compiled modules - into the bundle unless it is excluded here.
    "mypy", "mypy_extensions", "librt", "ast_serialize",
    "setuptools", "pkg_resources", "pip", "ruff", "PyInstaller",
]

a = Analysis(
    [str(ROOT / "src" / "prepflix" / "__main__.py")],
    pathex=[str(ROOT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=["prepflix.ui.main_window"],
    excludes=excludes,
    noarchive=False,
)

pyz = PYZ(a.pure)

if ONEFILE:
    exe = EXE(
        pyz, a.scripts, a.binaries, a.datas, [],
        name="PrepFlix",
        console=False,
        upx=False,
        icon=icon,
    )
else:
    exe = EXE(
        pyz, a.scripts, [],
        exclude_binaries=True,
        name="PrepFlix",
        console=False,
        upx=False,
        icon=icon,
    )
    coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="PrepFlix")
