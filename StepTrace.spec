# -*- mode: python ; coding: utf-8 -*-
# Build: pyinstaller StepTrace.spec --noconfirm
# Crea dist/StepTrace/ con l'eseguibile e le librerie già decompresse (avvio più rapido).

import re
import sys

# versione e autore nelle proprietà del file StepTrace.exe (Esplora risorse > Proprietà > Dettagli)
_ver = re.search(r'APP_VERSION = "([\d.]+)"', open("steptrace/paths.py", encoding="utf-8").read()).group(1)
_nums = tuple(int(x) for x in (_ver.split(".") + ["0", "0", "0"])[:4])
version_info = None
if sys.platform == "win32":
    from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable,
                                                     VarFileInfo, VarStruct, VSVersionInfo)
    version_info = VSVersionInfo(
        ffi=FixedFileInfo(filevers=_nums, prodvers=_nums),
        kids=[
            StringFileInfo([StringTable("041004B0", [
                StringStruct("CompanyName", "Giovanni Ciccarese"),
                StringStruct("FileDescription", "StepTrace"),
                StringStruct("FileVersion", _ver),
                StringStruct("InternalName", "StepTrace"),
                StringStruct("LegalCopyright", "© 2026 Giovanni Ciccarese"),
                StringStruct("OriginalFilename", "StepTrace.exe"),
                StringStruct("ProductName", "StepTrace"),
                StringStruct("ProductVersion", _ver),
            ])]),
            VarFileInfo([VarStruct("Translation", [0x0410, 1200])]),
        ],
    )

a = Analysis(
    ["StepTrace.pyw"],
    pathex=[],
    datas=[("steptrace/web", "steptrace/web"), ("assets", "assets")],
    hiddenimports=["PySide6.QtWebEngineWidgets", "PySide6.QtWebChannel", "PySide6.QtSvg",
                   "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets"],
    excludes=["tkinter", "PySide6.Qt3DCore", "PySide6.QtCharts", "PySide6.QtDataVisualization",
              "PySide6.QtQuick3D", "PySide6.QtBluetooth", "PySide6.QtSerialPort"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="StepTrace",
    icon="assets/steptrace.ico",
    console=False,
    version=version_info,
)
coll = COLLECT(exe, a.binaries, a.datas, name="StepTrace", strip=False, upx=False)
