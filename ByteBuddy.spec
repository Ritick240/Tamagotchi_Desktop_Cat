# PyInstaller spec for ByteBuddy.exe.  Build:  venv\Scripts\pyinstaller ByteBuddy.spec --noconfirm
#
# One-folder build (dist\ByteBuddy\ByteBuddy.exe + _internal\). A one-file build would unpack
# ~100 MB of Qt on every launch, and the exe also serves as Claude Code's status line command,
# which runs after every response, so start-up time matters.
# Windowed (no console). `ByteBuddy.exe --statusline` still reads stdin and writes stdout
# through the pipes Claude Code passes it.
import re
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules
from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct,
                                                 StringTable, VarFileInfo, VarStruct,
                                                 VSVersionInfo)

block_cipher = None

# Version resource (Properties -> Details; Task Manager shows FileDescription), taken from
# byte_pet/__init__.py so there's a single source of truth.
VERSION = re.search(r'__version__\s*=\s*"([^"]+)"',
                    Path("byte_pet/__init__.py").read_text(encoding="utf-8")).group(1)
_nums = tuple(int(n) for n in re.findall(r"\d+", VERSION)[:4])
VERSION_TUPLE = _nums + (0,) * (4 - len(_nums))
version_info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=VERSION_TUPLE, prodvers=VERSION_TUPLE, mask=0x3F, flags=0x0,
                      OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
    kids=[
        StringFileInfo([StringTable("040904B0", [
            StringStruct("FileDescription", "Byte desktop pet"),
            StringStruct("FileVersion", VERSION),
            StringStruct("InternalName", "ByteBuddy"),
            StringStruct("OriginalFilename", "ByteBuddy.exe"),
            StringStruct("ProductName", "ByteBuddy"),
            StringStruct("ProductVersion", VERSION),
        ])]),
        VarFileInfo([VarStruct("Translation", [0x0409, 1200])]),
    ],
)

datas = [
    ("assets/sprites", "assets/sprites"),
    ("assets/icons", "assets/icons"),
    ("assets/sounds", "assets/sounds"),
    ("integrations", "integrations"),
]

hiddenimports = (
    # integrations/byte_statusline.py is run with runpy, so its imports aren't seen statically
    ["urllib.request", "shutil", "subprocess", "json"]
    + collect_submodules("windows_toasts")
    + collect_submodules("winrt")
    + collect_submodules("pycaw")       # audio level (music / watch-with-me)
    + collect_submodules("cryptography.hazmat.primitives.ciphers")   # pet chat (AES-GCM)
)

# Qt modules Byte doesn't use; leaving them out keeps the folder much smaller.
excludes = [
    "tkinter", "unittest", "pydoc", "pytest", "PIL",
    "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuickWidgets",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebChannel",
    "PySide6.QtWebSockets", "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets",
    "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.QtCharts", "PySide6.QtDataVisualization",
    "PySide6.QtGraphs", "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtSql",
    "PySide6.QtTest", "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets", "PySide6.QtSvg",
    "PySide6.QtSvgWidgets", "PySide6.QtBluetooth", "PySide6.QtPositioning", "PySide6.QtLocation",
    "PySide6.QtSerialPort", "PySide6.QtSensors", "PySide6.QtDesigner", "PySide6.QtHelp",
    "PySide6.QtUiTools", "PySide6.QtXml", "PySide6.QtConcurrent", "PySide6.QtSpatialAudio",
    "PySide6.QtTextToSpeech", "PySide6.QtRemoteObjects", "PySide6.QtScxml",
    "PySide6.QtStateMachine", "PySide6.QtNfc", "PySide6.QtHttpServer",
]

a = Analysis(
    ["run_byte.pyw"],
    pathex=["."],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=excludes,
    noarchive=False,
)

# Drop Qt files Byte never loads. Plugins pull in big DLLs (the virtual keyboard needs QtQuick
# and Qml; qpdf needs QtPdf); without those plugins the DLLs are dead weight too.
# Kept: the qwindows platform, the modern Windows style, and qico (the tray icon is an .ico).
DROP_PREFIXES = (
    "PySide6/opengl32sw.dll", "PySide6/translations/",
    "PySide6/Qt6Quick", "PySide6/Qt6Qml", "PySide6/Qt6Pdf", "PySide6/Qt6VirtualKeyboard",
    "PySide6/Qt6Network", "PySide6/Qt6OpenGL", "PySide6/Qt6Svg",
    "PySide6/plugins/platforminputcontexts/", "PySide6/plugins/iconengines/",
    "PySide6/plugins/generic/", "PySide6/plugins/platforms/qdirect2d",
    "PySide6/plugins/platforms/qminimal", "PySide6/plugins/platforms/qoffscreen",
)
KEEP_IMAGEFORMATS = ("qico",)


def keep(entry) -> bool:
    dest = entry[0].replace("\\", "/")
    if dest.startswith(DROP_PREFIXES):
        return False
    if dest.startswith("PySide6/plugins/imageformats/"):
        return Path(dest).stem in KEEP_IMAGEFORMATS
    return True


a.binaries = [e for e in a.binaries if keep(e)]
a.datas = [e for e in a.datas if keep(e)]

pyz = PYZ(a.pure, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ByteBuddy",
    icon="assets/icons/byte.ico",
    version=version_info,
    console=False,
    disable_windowed_traceback=False,
    upx=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="ByteBuddy",
)
