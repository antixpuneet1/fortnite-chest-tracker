# -*- mode: python ; coding: utf-8 -*-
"""Windows build for Chest Tracker. Run with PyInstaller on Windows."""

from PyInstaller.utils.hooks import collect_all

pynput_datas, pynput_binaries, pynput_hidden = collect_all("pynput")
mss_datas, mss_binaries, mss_hidden = collect_all("mss")
try:
    loop_datas, loop_binaries, loop_hidden = collect_all("pyaudiowpatch")
except Exception:
    loop_datas, loop_binaries, loop_hidden = [], [], []

a = Analysis(
    ["src/chesttracker/__main__.py"],
    pathex=["src"],
    binaries=pynput_binaries + mss_binaries + loop_binaries,
    datas=pynput_datas + mss_datas + loop_datas,
    hiddenimports=pynput_hidden + mss_hidden + loop_hidden + ["cv2", "numpy", "pyaudiowpatch"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "tkinter"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ChestTracker",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="ChestTracker",
)
