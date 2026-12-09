# -*- mode: python ; coding: utf-8 -*-
"""
Cross-platform PyInstaller spec for Shazify.

Build commands:
  macOS:   pyinstaller Shazify.spec
  Windows: pyinstaller Shazify.spec
  Linux:   pyinstaller Shazify.spec

Output:
  macOS:   dist/Shazify.app
  Windows: dist/Shazify.exe
  Linux:   dist/Shazify
"""

import sys
import platform

block_cipher = None

# Determine platform-specific settings
is_mac = sys.platform == 'darwin'
is_windows = sys.platform == 'win32'

# Windows version info (shows in Properties > Details)
win_version_info = None
if is_windows:
    from PyInstaller.utils.win32.versioninfo import (
        VSVersionInfo, FixedFileInfo, StringFileInfo, StringTable, StringStruct, VarFileInfo, VarStruct,
    )
    win_version_info = VSVersionInfo(
        ffi=FixedFileInfo(
            filevers=(2, 10, 0, 0),
            prodvers=(2, 10, 0, 0),
            mask=0x3F,
            flags=0x0,
            OS=0x40004,       # VOS_NT_WINDOWS32
            fileType=0x1,     # VFT_APP
            subtype=0x0,
        ),
        kids=[
            StringFileInfo([
                StringTable('040904B0', [
                    StringStruct('CompanyName', 'Sunny Jayendra Patel'),
                    StringStruct('FileDescription', 'Shazify - Spotify Playlist Downloader'),
                    StringStruct('FileVersion', '2.10.0.0'),
                    StringStruct('InternalName', 'Shazify'),
                    StringStruct('LegalCopyright', 'Copyright (C) 2026 Sunny Jayendra Patel'),
                    StringStruct('OriginalFilename', 'Shazify.exe'),
                    StringStruct('ProductName', 'Shazify'),
                    StringStruct('ProductVersion', '2.10.0.0'),
                ]),
            ]),
            VarFileInfo([VarStruct('Translation', [0x0409, 0x04B0])]),
        ],
    )

# Icon files
if is_mac:
    icon_file = 'app.icns'
elif is_windows:
    icon_file = 'app.ico'
else:
    icon_file = None  # Linux doesn't use icons in the same way

# FFmpeg binaries (downloaded by CI before build)
import os
ffmpeg_dir = 'ffmpeg'
ffmpeg_datas = []
if os.path.exists(ffmpeg_dir):
    ffmpeg_datas = [(ffmpeg_dir, 'ffmpeg')]

a = Analysis(
    ['Spotify_Downloader.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('spotifydown_api.py', '.'),
        ('lyrics.py', '.'),
        ('Template.py', '.'),
        ('shazify_ui.py', '.'),
        ('scripts/write-now-playing.sh', 'scripts'),
        ('scripts/download-now-playing.sh', 'scripts'),
        ('assets/shazify-menubar.png', 'assets'),
        ('assets/shazify-menubar@2x.png', 'assets'),
        ('assets/shazify-logo-white.png', 'assets'),
        ('assets/shazify-mark.png', 'assets'),
    ] + ffmpeg_datas,
    hiddenimports=[
        'shazify_cli',
        'shazify_windows',
        'PyQt6',
        'PyQt6.QtCore',
        'PyQt6.QtGui',
        'PyQt6.QtWidgets',
        'mutagen',
        'mutagen.id3',
        'mutagen.easyid3',
        'yt_dlp',
        'requests',
        # macOS global hotkeys (⌘⇧D / ⌘⇧A) via NSEvent
        'objc',
        'AppKit',
        'Foundation',
        'CoreFoundation',
        'PyQt6.QtMultimedia',
        'PyQt6.QtNetwork',
        'PyQt6.QtSvg',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

if is_mac:
    # macOS: Create .app bundle
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name='Shazify',
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=True,
        console=False,  # No terminal window on macOS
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
        strip=False,
        upx=True,
        upx_exclude=[],
        name='Shazify',
    )
    app = BUNDLE(
        coll,
        name='Shazify.app',
        icon=icon_file,
        bundle_identifier='com.mohmedi.reza.shazify',
        info_plist={
            'CFBundleName': 'Shazify',
            'CFBundleDisplayName': 'Shazify',
            'CFBundleGetInfoString': 'Spotify Playlist Downloader',
            'CFBundleIdentifier': 'com.mohmedi.reza.shazify',
            'CFBundleIconFile': 'app',
            'CFBundleVersion': '2.10.0',
            'CFBundleShortVersionString': '2.10.0',
            'NSHumanReadableCopyright': '© 2026 Sunny Jayendra Patel',
            'NSHighResolutionCapable': True,
            'NSAppleEventsUsageDescription': (
                'Shazify reads the track playing in Spotify so you can queue '
                'and download it without copying links.'
            ),
            'NSAppleMusicUsageDescription': (
                'Shazify needs access to control and read Spotify playback '
                'for now-playing capture.'
            ),
        },
    )
else:
    # Windows/Linux: Create single executable
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.zipfiles,
        a.datas,
        [],
        name='Shazify',
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=True,
        upx_exclude=[],
        runtime_tmpdir=None,
        console=False,  # GUI mode, no terminal window
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
        icon=icon_file if icon_file else None,
        version=win_version_info,
    )

    if is_windows:
        # Windows-only console sibling for the headless CLI. Same PYZ, same
        # Analysis, same Spotify_Downloader.py entry - only the PE subsystem
        # differs: Shazify.exe is /SUBSYSTEM:WINDOWED (no console when
        # double-clicked) and shazify-cli.exe is /SUBSYSTEM:CONSOLE (the shell
        # waits for it and stdout reaches the terminal). A single PE can't be
        # both, and console=True + --hide-console is unreliable on Windows 11 /
        # Windows Terminal, so we ship both from one build - the
        # python.exe/pythonw.exe model. macOS/Linux need none of this.
        exe_cli = EXE(
            pyz,
            a.scripts,
            a.binaries,
            a.zipfiles,
            a.datas,
            [],
            name='shazify-cli',
            debug=False,
            bootloader_ignore_signals=False,
            strip=False,
            upx=True,
            upx_exclude=[],
            runtime_tmpdir=None,
            console=True,  # CLI mode: real console, shell waits for exit
            disable_windowed_traceback=False,
            argv_emulation=False,
            target_arch=None,
            codesign_identity=None,
            entitlements_file=None,
            icon=icon_file if icon_file else None,
            version=win_version_info,
        )
