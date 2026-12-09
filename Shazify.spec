# -*- mode: python ; coding: utf-8 -*-
"""
Cross-platform PyInstaller spec for Shazify — lean release builds.

Build:
  macOS / Windows / Linux: pyinstaller Shazify.spec

Notes:
  - PyQt6-WebEngine is intentionally excluded (opens donate in the system
    browser). Shipping Chromium would add ~100MB+ for little gain in a
    signed release.
  - Heavy unused Qt modules and test tooling are excluded to keep the PE /
    .app smaller and faster to cold-start.
"""

import os
import sys

block_cipher = None

is_mac = sys.platform == "darwin"
is_windows = sys.platform == "win32"

APP_VERSION = "2.12.0"
APP_VERSION_TUPLE = (2, 12, 0, 0)

win_version_info = None
if is_windows:
    from PyInstaller.utils.win32.versioninfo import (
        VSVersionInfo,
        FixedFileInfo,
        StringFileInfo,
        StringTable,
        StringStruct,
        VarFileInfo,
        VarStruct,
    )

    win_version_info = VSVersionInfo(
        ffi=FixedFileInfo(
            filevers=APP_VERSION_TUPLE,
            prodvers=APP_VERSION_TUPLE,
            mask=0x3F,
            flags=0x0,
            OS=0x40004,
            fileType=0x1,
            subtype=0x0,
        ),
        kids=[
            StringFileInfo(
                [
                    StringTable(
                        "040904B0",
                        [
                            StringStruct("CompanyName", "Reza Mohmedi"),
                            StringStruct(
                                "FileDescription",
                                "Shazify - Spotify Playlist Downloader",
                            ),
                            StringStruct("FileVersion", f"{APP_VERSION}.0"),
                            StringStruct("InternalName", "Shazify"),
                            StringStruct(
                                "LegalCopyright",
                                "Copyright (C) 2026 Reza Mohmedi",
                            ),
                            StringStruct("OriginalFilename", "Shazify.exe"),
                            StringStruct("ProductName", "Shazify"),
                            StringStruct("ProductVersion", f"{APP_VERSION}.0"),
                        ],
                    )
                ]
            ),
            VarFileInfo([VarStruct("Translation", [0x0409, 0x04B0])]),
        ],
    )

if is_mac:
    icon_file = "app.icns"
elif is_windows:
    icon_file = "app.ico"
else:
    icon_file = None

ffmpeg_dir = "ffmpeg"
ffmpeg_datas = [(ffmpeg_dir, "ffmpeg")] if os.path.exists(ffmpeg_dir) else []

# Platform-specific helpers — don't ship macOS bridge scripts on Windows.
datas = [
    ("spotifydown_api.py", "."),
    ("lyrics.py", "."),
    ("Template.py", "."),
    ("shazify_ui.py", "."),
    ("shazify_windows.py", "."),
    ("assets/shazify-menubar.png", "assets"),
    ("assets/shazify-menubar@2x.png", "assets"),
    ("assets/shazify-logo-white.png", "assets"),
    ("assets/shazify-mark.png", "assets"),
] + ffmpeg_datas
if is_mac:
    datas.extend(
        [
            ("scripts/write-now-playing.sh", "scripts"),
            ("scripts/download-now-playing.sh", "scripts"),
        ]
    )

# Drop modules that inflate the frozen tree without helping downloads / UI.
_excludes = [
    # Qt modules we never import
    "PyQt6.QtBluetooth",
    "PyQt6.QtNfc",
    "PyQt6.QtSensors",
    "PyQt6.QtSerialPort",
    "PyQt6.QtPositioning",
    "PyQt6.QtRemoteObjects",
    "PyQt6.QtTextToSpeech",
    "PyQt6.QtTest",
    "PyQt6.QtPdf",
    "PyQt6.QtPdfWidgets",
    "PyQt6.QtDesigner",
    "PyQt6.QtHelp",
    "PyQt6.QtOpenGL",
    "PyQt6.QtOpenGLWidgets",
    "PyQt6.QtQuick",
    "PyQt6.QtQuickWidgets",
    "PyQt6.QtQml",
    "PyQt6.Qt3DCore",
    "PyQt6.Qt3DRender",
    "PyQt6.QtCharts",
    "PyQt6.QtDataVisualization",
    "PyQt6.QtWebEngine",
    "PyQt6.QtWebEngineCore",
    "PyQt6.QtWebEngineWidgets",
    "PyQt6.QtWebEngineQuick",
    "PyQt6.QtWebChannel",
    "PyQt6.QtWebSockets",
    "PyQt6.QtHttpServer",
    # stdlib / tooling noise
    "tkinter",
    "turtle",
    "unittest",
    "test",
    "tests",
    "pytest",
    "doctest",
    "pydoc",
    "pdb",
    "idlelib",
    "lib2to3",
    "ensurepip",
    "venv",
    "xmlrpc",
    "multiprocessing.dummy",
]

_hiddenimports = [
    "shazify_cli",
    "shazify_windows",
    "PyQt6",
    "PyQt6.QtCore",
    "PyQt6.QtGui",
    "PyQt6.QtWidgets",
    "PyQt6.QtMultimedia",
    "PyQt6.QtNetwork",
    "PyQt6.QtSvg",
    "mutagen",
    "mutagen.id3",
    "mutagen.easyid3",
    "mutagen.flac",
    "mutagen.mp4",
    "yt_dlp",
    "requests",
]
if is_mac:
    _hiddenimports.extend(
        ["objc", "AppKit", "Foundation", "CoreFoundation"]
    )

a = Analysis(
    ["Spotify_Downloader.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=_hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=_excludes,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

# Drop leftover WebEngine / designer binaries if a hook still collected them.
a.binaries = [
    b
    for b in a.binaries
    if not any(
        tok in b[0].replace("\\", "/").lower()
        for tok in (
            "qtwebengine",
            "qt6webengine",
            "webenginecore",
            "webenginewidgets",
            "designer",
            "qtpdf",
            "qml/",
            "qtquick",
        )
    )
]
a.datas = [
    d
    for d in a.datas
    if not any(
        tok in d[0].replace("\\", "/").lower()
        for tok in (
            "qtwebengine",
            "qt6webengine",
            "webengine",
            "qml/",
            "translations/qtwebengine",
        )
    )
]

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

# strip helps macOS/Linux; on Windows it can break the PE — leave False there.
_do_strip = not is_windows

if is_mac:
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="Shazify",
        debug=False,
        bootloader_ignore_signals=False,
        strip=_do_strip,
        upx=True,
        console=False,
        disable_windowed_traceback=False,
        argv_emulation=True,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.zipfiles,
        a.datas,
        strip=_do_strip,
        upx=True,
        upx_exclude=[],
        name="Shazify",
    )
    app = BUNDLE(
        coll,
        name="Shazify.app",
        icon=icon_file,
        bundle_identifier="com.mohmedi.reza.shazify",
        info_plist={
            "CFBundleName": "Shazify",
            "CFBundleDisplayName": "Shazify",
            "CFBundleGetInfoString": "Spotify Playlist Downloader",
            "CFBundleIdentifier": "com.mohmedi.reza.shazify",
            "CFBundleIconFile": "app",
            "CFBundleVersion": APP_VERSION,
            "CFBundleShortVersionString": APP_VERSION,
            "NSHumanReadableCopyright": "© 2026 Reza Mohmedi",
            "NSHighResolutionCapable": True,
            "NSAppleEventsUsageDescription": (
                "Shazify reads the track playing in Spotify so you can queue "
                "and download it without copying links."
            ),
            "NSAppleMusicUsageDescription": (
                "Shazify needs access to control and read Spotify playback "
                "for now-playing capture."
            ),
        },
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.zipfiles,
        a.datas,
        [],
        name="Shazify",
        debug=False,
        bootloader_ignore_signals=False,
        strip=_do_strip,
        upx=True,
        upx_exclude=[],
        runtime_tmpdir=None,
        console=False,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
        icon=icon_file if icon_file else None,
        version=win_version_info,
    )

    if is_windows:
        exe_cli = EXE(
            pyz,
            a.scripts,
            a.binaries,
            a.zipfiles,
            a.datas,
            [],
            name="shazify-cli",
            debug=False,
            bootloader_ignore_signals=False,
            strip=False,
            upx=True,
            upx_exclude=[],
            runtime_tmpdir=None,
            console=True,
            disable_windowed_traceback=False,
            argv_emulation=False,
            target_arch=None,
            codesign_identity=None,
            entitlements_file=None,
            icon=icon_file if icon_file else None,
            version=win_version_info,
        )
