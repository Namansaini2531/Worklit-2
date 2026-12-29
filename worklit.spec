# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller build specification for Worklit (Windows standalone bundle)."""

from pathlib import Path

ROOT = Path(SPECPATH)

datas = [
    (str(ROOT / "schemas"), "schemas"),
]
dist_dir = ROOT / "frontend" / "dist"
if dist_dir.is_dir():
    datas.append((str(dist_dir), "frontend/dist"))

a = Analysis(
    [str(ROOT / "src" / "worklit" / "__main__.py")],
    pathex=[str(ROOT / "src")],
    binaries=[],
    datas=datas,
    hiddenimports=[
        "uvicorn.logging",
        "uvicorn.loops.auto",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan.on",
        "keyring.backends.Windows",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="Worklit",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)
