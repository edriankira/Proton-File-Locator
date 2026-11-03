# PyInstaller spec for Proton File Locator (one-folder build, wrapped into an AppImage).
from pathlib import Path

ROOT = Path(SPECPATH).parent

# Qt modules the app never imports; excluding them keeps the AppImage small.
QT_EXCLUDES = [
    f"PySide6.{m}" for m in (
        "QtWebEngineCore", "QtWebEngineWidgets", "QtWebEngineQuick", "QtWebChannel", "QtWebSockets",
        "QtQml", "QtQuick", "QtQuick3D", "QtQuickWidgets", "Qt3DCore", "Qt3DRender", "QtCharts",
        "QtDataVisualization", "QtGraphs", "QtMultimedia", "QtMultimediaWidgets", "QtNetwork",
        "QtPdf", "QtPdfWidgets", "QtPositioning", "QtLocation", "QtSensors", "QtSerialPort",
        "QtBluetooth", "QtNfc", "QtSql", "QtTest", "QtDesigner", "QtHelp", "QtOpenGL",
        "QtOpenGLWidgets", "QtRemoteObjects", "QtScxml", "QtSpatialAudio", "QtTextToSpeech",
        "QtVirtualKeyboard", "QtHttpServer", "QtUiTools", "QtXml", "QtConcurrent", "QtDBus",
    )
]

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    datas=[
        (str(ROOT / "database" / "migrations"), "database/migrations"),
        (str(ROOT / "assets"), "assets"),
    ],
    hiddenimports=["watchdog.observers.inotify"],
    excludes=QT_EXCLUDES + ["tkinter", "pytest", "PyInstaller"],
    noarchive=False,
)
# Use the host's fontconfig/freetype: a bundled older fontconfig cannot parse newer
# /etc/fonts configs (as on current SteamOS) and breaks font fallback.
HOST_LIBS = ("libfontconfig.so", "libfreetype.so")
a.binaries = [b for b in a.binaries if not Path(b[0]).name.startswith(HOST_LIBS)]

pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="proton-file-locator",
    strip=False,
    upx=False,
    console=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="proton-file-locator", strip=False, upx=False)
