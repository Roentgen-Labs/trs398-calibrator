# PyInstaller spec of the Windows program: the desktop app in one file, dist/trs398.exe, without a console window.
#
# From the repository root, in an environment with PyInstaller (the release workflow pins its version):
#
#     pyinstaller --noconfirm --clean packaging/trs398.spec
#
# The package is taken from src/, so it need not be installed. Its data files are the ones pyproject.toml lists
# under [tool.setuptools.package-data] (the JSON tables and the output lab page), so the program and the wheel
# always carry the same files.

import re
import tomllib
from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo,
    StringFileInfo,
    StringStruct,
    StringTable,
    VarFileInfo,
    VarStruct,
    VSVersionInfo,
)

ROOT = Path(SPECPATH).parent  # noqa: F821 (defined by PyInstaller)
PACKAGE = ROOT / "src" / "trs398"

VERSION = re.search(r'^__version__ = "([^"]+)"', (PACKAGE / "__init__.py").read_text(encoding="utf-8"), re.M)[1]
PACKAGE_DATA = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["setuptools"]["package-data"]
DATAS = [(str(PACKAGE / pattern), str(Path("trs398", pattern).parent)) for pattern in PACKAGE_DATA["trs398"]]

# Shown in the file's Properties → Details in Windows.
_numbers = (*(int(n) for n in re.findall(r"\d+", VERSION)[:3]), 0)
VERSION_INFO = VSVersionInfo(
    ffi=FixedFileInfo(filevers=_numbers, prodvers=_numbers),
    kids=[
        StringFileInfo([StringTable("040904B0", [
            StringStruct("CompanyName", "Roentgen Labs"),
            StringStruct("FileDescription", "trs398: TRS-398 Rev.1 photon and electron beam calibration"),
            StringStruct("FileVersion", VERSION),
            StringStruct("InternalName", "trs398"),
            StringStruct("LegalCopyright", "Copyright (c) 2026 Roentgen Labs. MIT License."),
            StringStruct("OriginalFilename", "trs398.exe"),
            StringStruct("ProductName", "trs398"),
            StringStruct("ProductVersion", VERSION),
        ])]),
        VarFileInfo([VarStruct("Translation", [0x0409, 1200])]),
    ],
)

a = Analysis(  # noqa: F821
    [str(ROOT / "packaging" / "trs398_gui.py")],
    pathex=[str(ROOT / "src")],
    datas=DATAS,
    # The web app (`trs398 app`) is not part of the program: keep Streamlit out even if it is installed.
    excludes=["streamlit"],
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821

exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="trs398",
    console=False,
    upx=False,  # compressed programs are flagged by virus scanners more often
    version=VERSION_INFO,
)
