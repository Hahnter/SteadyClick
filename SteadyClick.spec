# -*- mode: python ; coding: utf-8 -*-

import sys
import zipfile
from pathlib import Path

sys.path.insert(0, SPECPATH)
from steadyclick.icon import write_ico  # noqa: E402

# The icon is drawn in code; write the .ico for the executable into build/.
ICON = Path("build") / "SteadyClick.ico"
write_ico(ICON)

# Python 3.14's Tcl/Tk 9 libraries are stored in zip archives. Current
# PyInstaller detection can miss them, so include their extracted contents.
data_files = [("LICENSE", "."), ("THIRD_PARTY_NOTICES.md", ".")]
tcl_root = Path(sys.base_prefix) / "tcl"
runtime_data = Path("build") / "tcl_runtime"
for pattern, member, destination in (
    ("libtcl*.zip", "tcl_library", "_tcl_data"),
    ("libtk*.zip", "tk_library", "_tk_data"),
):
    archives = list(tcl_root.glob(pattern))
    if archives:
        if not (runtime_data / member).is_dir():
            with zipfile.ZipFile(archives[0]) as archive:
                archive.extractall(runtime_data)
        data_files.append((str(runtime_data / member), destination))

a = Analysis(
    ['run.py'],
    pathex=[],
    binaries=[],
    datas=data_files,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='SteadyClick',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    version='version_info.txt',
    icon=str(ICON),
)
