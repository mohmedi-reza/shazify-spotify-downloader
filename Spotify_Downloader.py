#
"""
Shazify (Spotify Downloader)
Made by Reza Mohmedi — https://github.com/mohmedi-reza

EDUCATIONAL PROJECT DISCLAIMER:
This software is provided for educational purposes only.
Users are solely responsible for ensuring compliance with applicable laws in their jurisdiction.
This software should only be used with content you own or have permission to download.
See DISCLAIMER.md for full terms.
"""

from __future__ import annotations

__version__ = "2.9.0"
APP_NAME = "Shazify"
APP_TAGLINE = ""

import atexit
import collections
import concurrent.futures
import contextlib
import faulthandler
import io
import json
import logging
import os
import platform
import re
import shutil
import signal
import sys
import tempfile
import threading
import time
import webbrowser
from logging.handlers import RotatingFileHandler

import requests
from mutagen.easyid3 import EasyID3
from mutagen.id3 import APIC, ID3, USLT
from PyQt6.QtCore import (
    QFileSystemWatcher,
    Qt,
    QThread,
    QTimer,
    pyqtSignal,
    pyqtSlot,
)
from yt_dlp import YoutubeDL

from lyrics import fetch_lyrics
from spotifydown_api import (
    ContentUnavailableError,
    ExtractionError,
    NetworkError,
    PlaylistClient,
    PlaylistInfo,
    RateLimitError,
    SpotifyDownAPIError,
    cap_filename,
    detect_spotify_url_type,
    sanitize_filename,
)

# The window needs qt's gui libraries, and those need a display stack (libGL, libEGL,
# xkbcommon) that a server or a container doesn't have. The engine and the cli use
# none of it, so a failed import here only matters when a window is asked for.
try:
    from PyQt6.QtGui import QAction, QCursor, QIcon, QImage, QKeySequence, QPixmap, QShortcut
    from PyQt6.QtWidgets import (
        QApplication,
        QCheckBox,
        QComboBox,
        QDialog,
        QDialogButtonBox,
        QFileDialog,
        QGraphicsDropShadowEffect,
        QHBoxLayout,
        QListWidgetItem,
        QMainWindow,
        QMenu,
        QMessageBox,
        QPushButton,
        QSystemTrayIcon,
        QVBoxLayout,
    )

    from shazify_ui import PreviewPanel, QueueRow, StatusBanner
    from Template import Ui_MainWindow
except ImportError as _gui_error:
    GUI_IMPORT_ERROR: ImportError | None = _gui_error
    # inert bases, so the window classes below still define
    QDialog = QMainWindow = type("_NoGui", (), {})  # type: ignore[misc,assignment]
    Ui_MainWindow = type("_NoGuiForm", (), {})  # type: ignore[misc,assignment]
else:
    GUI_IMPORT_ERROR = None

# Module logger. Stays a no-op (no handlers) until _setup_logging() runs at
# startup, so importing this module in tests stays silent and writes nothing.
log = logging.getLogger("shazify")

# AppKit status-item target must be a *module-level* NSObject subclass.
# Defining it inside a function breaks PyObjC registration and the item vanishes.
_SHAZIFY_STATUS_OWNER = None
try:
    from Foundation import NSObject as _NSObject

    class ShazifyStatusTarget(_NSObject):
        def show_(self, _sender):
            owner = _SHAZIFY_STATUS_OWNER
            if owner is not None:
                QTimer.singleShot(0, owner.restore_from_tray)

        def hide_(self, _sender):
            owner = _SHAZIFY_STATUS_OWNER
            if owner is not None:
                QTimer.singleShot(0, owner.hide_to_tray)

        def quit_(self, _sender):
            owner = _SHAZIFY_STATUS_OWNER
            if owner is not None:
                QTimer.singleShot(0, owner.exitprogram)

        def capture_(self, _sender):
            owner = _SHAZIFY_STATUS_OWNER
            if owner is not None:
                QTimer.singleShot(0, owner._add_now_playing_to_queue)

        def downloadNow_(self, _sender):
            owner = _SHAZIFY_STATUS_OWNER
            if owner is not None:
                QTimer.singleShot(0, owner._download_now_playing)

        def toggle_(self, _sender):
            """Spotify-style: left click toggles the popover; right click opens menu."""
            owner = _SHAZIFY_STATUS_OWNER
            if owner is None:
                return
            try:
                from AppKit import NSApp, NSEventTypeRightMouseUp, NSEventTypeRightMouseDown

                event = NSApp.currentEvent()
                et = int(event.type()) if event is not None else -1
                if et in (int(NSEventTypeRightMouseUp), int(NSEventTypeRightMouseDown)):
                    QTimer.singleShot(0, owner._pop_status_context_menu)
                    return
            except Exception:
                pass
            QTimer.singleShot(0, owner._toggle_from_status_item)

except Exception:  # AppKit/Foundation unavailable (non-macOS import)
    ShazifyStatusTarget = None  # type: ignore[misc, assignment]


def _log_excepthook(exc_type, exc, tb):
    """Route uncaught main-thread exceptions to the log before the default handler."""
    # ctrl+c and an intentional sys.exit() are clean exits, not crashes
    if not issubclass(exc_type, (KeyboardInterrupt, SystemExit)):
        with contextlib.suppress(Exception):
            log.critical("uncaught exception", exc_info=(exc_type, exc, tb))
    if sys.stderr is not None:  # windowed builds have no stderr to write to
        sys.__excepthook__(exc_type, exc, tb)


def _thread_excepthook(args):
    """Same, for python threads; qt threads log inside their own run()."""
    if issubclass(args.exc_type, SystemExit):
        return
    with contextlib.suppress(Exception):
        log.critical(
            "uncaught exception in thread %s",
            args.thread.name if args.thread else "?",
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )


def _install_crash_handlers() -> None:
    """Make every abnormal exit land in the log; logging is our only diagnostic."""
    sys.excepthook = _log_excepthook
    threading.excepthook = _thread_excepthook
    # faulthandler catches native crashes (qt/ffmpeg segfaults) excepthook can't;
    # crash.log sits next to shazify.log and stays open for the process lifetime.
    with contextlib.suppress(Exception):
        crash_path = os.path.join(os.path.dirname(log_file_path()), "crash.log")
        faulthandler.enable(open(crash_path, "a"))  # noqa: SIM115
    atexit.register(lambda: log.info("==== shazify session end ===="))


class _YtdlpLog:
    """Bridge yt-dlp's own output into our log and remember the last error.

    With ignoreerrors=True a failed download won't raise, so capturing error()
    here is the only way to record *why* no audio file landed (bot-block vs
    unavailable vs format vs nsig). Routine yt-dlp chatter goes to our DEBUG so
    the default INFO log stays lean.
    """

    def __init__(self):
        self.last_error = None

    def debug(self, msg):
        log.debug("yt-dlp: %s", msg)

    info = debug

    def warning(self, msg):
        log.debug("yt-dlp warning: %s", msg)

    def error(self, msg):
        self.last_error = msg
        log.debug("yt-dlp error: %s", msg)


def _bundle_root() -> str:
    """Repo root in source runs; PyInstaller extract dir when frozen."""
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
    return os.path.dirname(os.path.abspath(__file__))


def _nowplaying_helper_path() -> str | None:
    """Path to write-now-playing.sh (Application Support preferred, then bundle)."""
    support = os.path.join(
        os.path.expanduser("~"), "Library", "Application Support", "Shazify", "write-now-playing.sh"
    )
    candidates = [
        support,
        os.path.join(_bundle_root(), "scripts", "write-now-playing.sh"),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "scripts", "write-now-playing.sh"),
    ]
    for path in candidates:
        if os.path.isfile(path):
            return path
    return None


def _ensure_macos_spotify_bridge() -> None:
    """Copy the Spotify bridge into Application Support and load its LaunchAgent.

    Automation TCC attaches to osascript/bash, not the frozen binary, so the
    helper must exist on disk even when Shazify.app is opened from anywhere.
    """
    if sys.platform != "darwin":
        return
    import shutil
    import subprocess

    support = _config_dir()
    dest = os.path.join(support, "write-now-playing.sh")
    bundled = os.path.join(_bundle_root(), "scripts", "write-now-playing.sh")
    source = bundled if os.path.isfile(bundled) else _nowplaying_helper_path()
    if source and os.path.isfile(source):
        try:
            if os.path.abspath(source) != os.path.abspath(dest):
                shutil.copy2(source, dest)
            os.chmod(dest, 0o755)
        except OSError as exc:
            log.warning("could not install now-playing helper: %s", exc)
            return
    else:
        log.warning("write-now-playing.sh missing from bundle; Spotify now-playing will not work")
        return

    agent_dir = os.path.join(os.path.expanduser("~"), "Library", "LaunchAgents")
    agent_plist = os.path.join(agent_dir, "local.shazify.nowplaying.plist")
    try:
        os.makedirs(agent_dir, exist_ok=True)
        plist = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>local.shazify.nowplaying</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string>{dest}</string>
  </array>
  <key>StartInterval</key><integer>2</integer>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>{support}/nowplaying-agent.log</string>
  <key>StandardErrorPath</key><string>{support}/nowplaying-agent.log</string>
</dict>
</plist>
"""
        with open(agent_plist, "w", encoding="utf-8") as f:
            f.write(plist)
        uid = os.getuid()
        subprocess.run(
            ["launchctl", "bootout", f"gui/{uid}/local.shazify.nowplaying"],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        subprocess.run(
            ["launchctl", "bootstrap", f"gui/{uid}", agent_plist],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception as exc:
        log.warning("could not load now-playing LaunchAgent: %s", exc)


def get_ffmpeg_path():
    """Get path to FFmpeg - checks bundled first, then system paths."""
    # Check bundled FFmpeg first (for PyInstaller builds)
    if getattr(sys, "frozen", False):
        base_path = sys._MEIPASS
        if sys.platform == "win32":
            ffmpeg = os.path.join(base_path, "ffmpeg", "ffmpeg.exe")
        else:
            ffmpeg = os.path.join(base_path, "ffmpeg", "ffmpeg")
        if os.path.exists(ffmpeg):
            return os.path.join(base_path, "ffmpeg")

    # Check common system paths (for homebrew/system installs)
    ffmpeg_name = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
    common_paths = [
        "/opt/homebrew/bin",  # macOS ARM homebrew
        "/usr/local/bin",  # macOS Intel homebrew / Linux
        "/usr/bin",  # Linux system
    ]
    if sys.platform == "win32":
        # package managers put these on PATH, so shutil.which below usually
        # wins first; these cover the install-then-same-shell case, and are
        # read from each tool's own env var so a relocated install still hits
        choco = os.environ.get("CHOCOLATEYINSTALL") or r"C:\ProgramData\chocolatey"
        scoop = os.environ.get("SCOOP") or os.path.join(os.path.expanduser("~"), "scoop")
        common_paths += [
            os.path.join(choco, "bin"),
            os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Links"),
            os.path.join(os.environ.get("PROGRAMFILES", r"C:\Program Files"), "WinGet", "Links"),
            os.path.join(scoop, "shims"),
            r"C:\ffmpeg\bin",  # the unzip convention, the one that never lands on PATH
        ]

    for path in common_paths:
        ffmpeg = os.path.join(path, ffmpeg_name)
        if os.path.exists(ffmpeg):
            return path

    # Check if ffmpeg is in PATH
    import shutil

    ffmpeg_in_path = shutil.which("ffmpeg")
    if ffmpeg_in_path:
        return os.path.dirname(ffmpeg_in_path)

    # On Windows, check user/machine environment in case PATH was modified recently
    if sys.platform == "win32":
        try:
            import winreg

            for hkey in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                sub = (
                    r"Environment"
                    if hkey == winreg.HKEY_CURRENT_USER
                    else r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"
                )
                try:
                    with winreg.OpenKey(hkey, sub) as key:
                        val, _ = winreg.QueryValueEx(key, "PATH")
                        for p in val.split(os.pathsep):
                            expanded = os.path.expandvars(p.strip())
                            if expanded and os.path.exists(os.path.join(expanded, "ffmpeg.exe")):
                                return expanded
                except OSError:
                    pass
        except Exception:
            pass
        return _winget_ffmpeg_dir()

    return None


def _winget_ffmpeg_dir() -> str | None:
    """The folder of an ffmpeg.exe winget installed but left unreachable.

    winget unpacks a portable package under its Packages root and then links
    its commands or puts the folder on PATH. An upgrade can drop that PATH
    entry without adding the link (microsoft/winget-cli#6461), which leaves
    an installed ffmpeg that nothing above can see.

    ref: https://learn.microsoft.com/en-us/windows/package-manager/winget/settings#portablepackageuserroot-setting
    """
    roots = [
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Packages"),
        os.path.join(os.environ.get("PROGRAMFILES", r"C:\Program Files"), "WinGet", "Packages"),
    ]
    for root in roots:
        try:
            packages = sorted(d for d in os.listdir(root) if "ffmpeg" in d.lower())
        except OSError:
            continue
        for package in packages:
            for folder, _dirs, files in os.walk(os.path.join(root, package)):
                if any(name.lower() == "ffmpeg.exe" for name in files):
                    return folder
    return None


# yt-dlp's own preference order; deno's runtime only gets fixes until about october 2027
_JS_RUNTIMES = ("deno", "node")


def _js_runtime_candidates(name: str) -> list[str]:
    """PATH first, then the usual install spots, since a Finder-launched app gets a bare PATH."""
    exe = f"{name}.exe" if sys.platform == "win32" else name
    home = os.path.expanduser("~")
    candidates = [shutil.which(name)]
    if name == "deno":
        candidates.append(os.path.join(home, ".deno", "bin", exe))
    if sys.platform == "win32":
        scoop = os.environ.get("SCOOP") or os.path.join(home, "scoop")
        choco = os.environ.get("CHOCOLATEYINSTALL") or r"C:\ProgramData\chocolatey"
        candidates += [
            os.path.expandvars(rf"%LOCALAPPDATA%\Microsoft\WinGet\Links\{exe}"),
            os.path.join(scoop, "shims", exe),
            os.path.join(choco, "bin", exe),
            os.path.join(os.environ.get("PROGRAMFILES", r"C:\Program Files"), "nodejs", exe),
        ]
    else:
        candidates += [f"/opt/homebrew/bin/{name}", f"/usr/local/bin/{name}"]
    return [c for c in dict.fromkeys(candidates) if c and os.path.isfile(c)]


def find_js_runtime() -> tuple[str, str] | None:
    """(name, path) of a javascript runtime yt-dlp supports, which a logged-in youtube
    session needs for its challenge solver. yt-dlp judges the version, so this never
    accepts a runtime yt-dlp would then refuse."""
    from yt_dlp.globals import supported_js_runtimes

    for name in _JS_RUNTIMES:
        runtime = supported_js_runtimes.value.get(name)
        for path in _js_runtime_candidates(name) if runtime else ():
            info = runtime(path=path).info
            if info and info.supported:
                return name, path
    return None


def _read_cookie_jar(path: str):
    """Load a cookies.txt without yt-dlp echoing malformed lines (cookie values) to stderr."""
    from yt_dlp.cookies import YoutubeDLCookieJar

    jar = YoutubeDLCookieJar(path)
    with contextlib.redirect_stderr(io.StringIO()):
        jar.load()
    return jar


def _cookies_text(path: str) -> str:
    """The file's valid cookies, re-serialized for yt-dlp's private copies."""
    jar = _read_cookie_jar(path)
    fd, tmp = tempfile.mkstemp(prefix="shazify-cookies-", suffix=".txt")
    os.close(fd)
    try:
        jar.save(tmp)
        with open(tmp, encoding="utf-8") as f:
            return f.read()
    finally:
        with contextlib.suppress(OSError):
            os.remove(tmp)


def cookies_problem(path: str) -> tuple[str, str] | None:
    """(error code, message) when a youtube cookies file can't be used, else None."""
    if not os.path.isfile(path):
        return "cookies_unusable", f"cookies file not found: {path}"
    try:
        jar = _read_cookie_jar(path)
    except Exception:
        return "cookies_unusable", f"not a netscape cookies.txt file: {path}"
    if not any(
        c.domain.lstrip(".") == "youtube.com" or c.domain.endswith(".youtube.com") for c in jar
    ):
        return "cookies_unusable", f"no youtube.com cookies in {path}"
    if find_js_runtime() is None:
        return (
            "deno_missing",
            "no supported javascript runtime (deno, or node 22+); youtube needs one with cookies",
        )
    return None


# Browsers yt-dlp can read YouTube cookies from. Order is platform-friendly.
COOKIE_BROWSERS = (
    ("safari", "Safari"),
    ("chrome", "Chrome"),
    ("firefox", "Firefox"),
    ("edge", "Edge"),
    ("brave", "Brave"),
    ("chromium", "Chromium"),
    ("opera", "Opera"),
    ("vivaldi", "Vivaldi"),
)


def cookie_browsers_for_platform() -> list[tuple[str, str]]:
    """Browsers that make sense to offer on this OS (Safari is macOS-only)."""
    if sys.platform == "darwin":
        return list(COOKIE_BROWSERS)
    return [(key, label) for key, label in COOKIE_BROWSERS if key != "safari"]


def youtube_cookies_problem(
    *,
    cookies_file: str | None = None,
    cookies_from_browser: str | None = None,
) -> tuple[str, str] | None:
    """Preflight for either cookies source the desktop app / CLI can enable."""
    browser = (cookies_from_browser or "").strip().lower() or None
    if browser:
        known = {key for key, _ in COOKIE_BROWSERS}
        if browser not in known:
            return "cookies_unusable", f"unknown browser for YouTube cookies: {browser}"
        if find_js_runtime() is None:
            return (
                "deno_missing",
                "no supported javascript runtime (deno, or node 22+); youtube needs one with cookies",
            )
        return None
    if cookies_file:
        return cookies_problem(os.path.expanduser(cookies_file))
    return None


def youtube_gate_fix_message(
    *,
    cookies_file: str | None = None,
    cookies_from_browser: str | None = None,
) -> str:
    """One plain-language notice when YouTube's bot gate refuses the network."""
    if cookies_from_browser:
        return (
            "YouTube is still asking this network to prove it isn't a bot, even with "
            f"cookies from {cookies_from_browser}. Open that browser, sign in to YouTube "
            "again, then retry — or pick another browser in Settings → YouTube cookies."
        )
    if cookies_file:
        return (
            "YouTube is still asking this network to prove it isn't a bot with your "
            "cookies loaded, which usually means they have expired. Export a fresh "
            "cookies.txt, or switch to “From browser” in Settings → YouTube cookies."
        )
    return (
        "YouTube is asking this network to prove it isn't a bot, so downloads are "
        "being refused. This is applied to your IP, not to Shazify.\n\n"
        "Fix it in Settings → YouTube cookies: pick the browser where you are signed "
        "into YouTube (needs Deno or Node 22+), or try another network / wait a few hours."
    )


# Supported output formats. "lossy" means quality/bitrate applies; "lossless"
# means the ffmpeg postprocessor ignores preferredquality.
SUPPORTED_FORMATS = {
    "mp3": {"ext": "mp3", "lossy": True},
    "m4a": {"ext": "m4a", "lossy": True},
    "opus": {"ext": "opus", "lossy": True},
    "flac": {"ext": "flac", "lossy": False},
    "wav": {"ext": "wav", "lossy": False},
}
SUPPORTED_QUALITIES = ("128", "192", "256", "320")
# "auto" keeps whatever rate the source stream has (YouTube audio is 48 kHz).
SUPPORTED_SAMPLE_RATES = ("auto", "44100", "48000")
# whole-window scale in percent, on top of the system's own display scaling
SUPPORTED_UI_SCALES = ("75", "90", "100", "125", "150", "175", "200")
# the frameless card is a fixed composition; this is its size in logical pixels
WINDOW_W, WINDOW_H = 400, 680
# Side preview drawer width beyond the main card (OPEN_WIDTH - TUCK)
PREVIEW_EXTRA_W = 287


class _Setting:
    """One user setting: config key, validation, scraper wiring, CLI surface."""

    __slots__ = ("key", "default", "kind", "choices", "scraper_kwarg", "cli_flag", "help")

    def __init__(self, key, default, kind, choices=(), scraper_kwarg=None, cli_flag=None, help=""):
        self.key = key
        self.default = default
        self.kind = kind  # "choice" | "bool" | "path"
        self.choices = choices
        self.scraper_kwarg = scraper_kwarg
        self.cli_flag = cli_flag
        self.help = help

    def coerce(self, value):
        """Validated value or the default - never raises on user data."""
        if self.kind == "bool":
            return value if isinstance(value, bool) else self.default
        if self.kind == "choice":
            return value if value in self.choices else self.default
        return value if isinstance(value, str) or value is None else self.default


# Single source of truth for user settings. Config load/validation, scraper
# construction, and every CLI flag derive from this - a new setting added
# here reaches the CLI with zero CLI changes (the dialog row stays bespoke).
SETTINGS = (
    _Setting("download_path", None, "path", help="where downloads land"),
    _Setting(
        "format",
        "mp3",
        "choice",
        tuple(SUPPORTED_FORMATS),
        scraper_kwarg="audio_format",
        cli_flag="--format",
        help="audio format",
    ),
    _Setting(
        "quality",
        "192",
        "choice",
        SUPPORTED_QUALITIES,
        scraper_kwarg="audio_quality",
        cli_flag="--quality",
        help="bitrate in kbps, lossy formats only",
    ),
    _Setting(
        "sample_rate",
        "auto",
        "choice",
        SUPPORTED_SAMPLE_RATES,
        scraper_kwarg="sample_rate",
        cli_flag="--sample-rate",
        help="output sample rate, applies to mp3/flac/wav",
    ),
    _Setting(
        "include_track_number",
        False,
        "bool",
        scraper_kwarg="include_track_number",
        cli_flag="--track-numbers",
        help="prefix filenames with playlist position",
    ),
    _Setting(
        "artist_first",
        False,
        "bool",
        scraper_kwarg="artist_first",
        cli_flag="--artist-first",
        help='name files "Artist - Song" instead of "Song - Artist"',
    ),
    _Setting(
        "title_only",
        False,
        "bool",
        scraper_kwarg="title_only",
        cli_flag="--title-only",
        help="name files by song title alone; the artist stays in the tags",
    ),
    _Setting(
        "loose_match",
        False,
        "bool",
        scraper_kwarg="loose_match",
        cli_flag="--loose-match",
        help="fall back to the closest result when strict matching finds nothing",
    ),
    _Setting(
        "lyrics",
        False,
        "bool",
        scraper_kwarg="fetch_lyrics",
        cli_flag="--lyrics",
        help="embed song lyrics from lrclib.net (sends artist and title to that service)",
    ),
    _Setting(
        "cookies_file",
        None,
        "path",
        scraper_kwarg="cookies_file",
        cli_flag="--cookies",
        help="youtube cookies.txt for networks youtube gates (needs deno or node 22+)",
    ),
    _Setting(
        "cookies_from_browser",
        None,
        "str",
        scraper_kwarg="cookies_from_browser",
        cli_flag="--cookies-from-browser",
        help="pull fresh YouTube cookies from a browser (chrome, safari, firefox, …)",
    ),
    _Setting(
        "ui_scale",
        "100",
        "choice",
        SUPPORTED_UI_SCALES,
        help="window and text size in percent, on top of the system's display scaling",
    ),
    _Setting(
        "add_meta_tags",
        True,
        "bool",
        help="the desktop window's Add Meta Tags box (the cli always writes tags)",
    ),
    _Setting(
        "show_preview",
        True,
        "bool",
        help="the desktop window's Preview checkbox (side drawer)",
    ),
    _Setting(
        "auto_download",
        False,
        "bool",
        help="when on, Shazify downloads each new Spotify track as it plays and retries failures",
    ),
)


def scraper_kwargs_from(settings: dict) -> dict:
    """Registry-derived MusicScraper kwargs from a config/settings dict."""
    return {s.scraper_kwarg: settings.get(s.key, s.default) for s in SETTINGS if s.scraper_kwarg}


# Resume manifest: JSON-lines file per playlist folder recording landed tracks,
# so a rate-limited playlist finishes across sessions instead of restarting (#40).
MANIFEST_FILENAME = ".shazify-manifest.jsonl"

# One writer per playlist folder, across every desktop window and terminal.
LOCK_FILENAME = ".shazify.lock"


class FolderLockedError(RuntimeError):
    """Another live shazify process is writing to this folder."""


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED
        if handle:
            ctypes.windll.kernel32.CloseHandle(handle)
            return True
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _lock_file_pid(path: str) -> int | None:
    with contextlib.suppress(OSError, ValueError), open(path, encoding="utf-8") as fh:
        return int(fh.read().strip())
    return None


def read_lock_pid(folder: str) -> int | None:
    """Pid of the live process holding folder's lock, or None."""
    pid = _lock_file_pid(os.path.join(folder, LOCK_FILENAME))
    return pid if pid is not None and _pid_alive(pid) else None


# a lock with no pid yet is a process mid-claim, not a stale lock, until it's this old
_LOCK_CLAIM_GRACE_S = 5


@contextlib.contextmanager
def folder_lock(folder: str):
    """Hold folder for this process; a lock left by a dead process is claimed."""
    path = os.path.join(folder, LOCK_FILENAME)
    for _ in range(2):
        try:
            # O_EXCL makes the claim atomic, so two processes starting together can't both win
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            holder = _lock_file_pid(path)
            if holder is not None and holder != os.getpid() and _pid_alive(holder):
                raise FolderLockedError(
                    f"another Shazify download (pid {holder}) is already writing to {folder}; "
                    f"if none is running, delete {LOCK_FILENAME} there"
                ) from None
            if holder is None:
                with contextlib.suppress(OSError):
                    if time.time() - os.path.getmtime(path) < _LOCK_CLAIM_GRACE_S:
                        raise FolderLockedError(
                            f"another Shazify download is already writing to {folder}"
                        ) from None
            with contextlib.suppress(OSError):
                os.remove(path)
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(str(os.getpid()))
        break
    else:
        raise FolderLockedError(f"another Shazify download is already writing to {folder}")
    try:
        yield
    finally:
        if read_lock_pid(folder) == os.getpid():
            with contextlib.suppress(OSError):
                os.remove(path)


def _migrate_legacy_config(new_path: str, base: str) -> None:
    """One-time copy of queue/config/history from legacy Sunnify or Mono folders."""
    names = ("config.json", "queue.json", "history.json")
    if any(os.path.isfile(os.path.join(new_path, n)) for n in names):
        return
    for legacy in ("Sunnify", "Mono"):
        old = os.path.join(base, legacy)
        if not os.path.isdir(old):
            continue
        copied = False
        for name in names:
            src = os.path.join(old, name)
            dst = os.path.join(new_path, name)
            if os.path.isfile(src) and not os.path.isfile(dst):
                with contextlib.suppress(OSError):
                    import shutil

                    shutil.copy2(src, dst)
                    copied = True
        if copied:
            with contextlib.suppress(Exception):
                log.info("migrated settings from %s → %s", old, new_path)
            return


def _config_dir() -> str:
    """Return the per-user config directory, creating it if needed."""
    import json as _json  # noqa: F401 (used by load/save)

    if sys.platform == "win32":
        base = os.environ.get("APPDATA", os.path.expanduser("~"))
    elif sys.platform == "darwin":
        base = os.path.join(os.path.expanduser("~"), "Library", "Application Support")
    else:
        base = os.environ.get("XDG_CONFIG_HOME", os.path.join(os.path.expanduser("~"), ".config"))
    path = os.path.join(base, "Shazify")
    os.makedirs(path, exist_ok=True)
    _migrate_legacy_config(path, base)
    return path


def _log_dir() -> str:
    """Return the per-user log directory path (does not create it).

    Pure path computation, no filesystem side effects, so callers that only
    need the string (e.g. a settings tooltip) don't create stray folders;
    setup_logging() and _open_logs() create the dir when they actually use it.

    Uses each platform's conventional spot for app logs (not config), so the
    files are where a user (or a support request) would expect them:
      windows -> %LOCALAPPDATA%\\Shazify\\logs
      macOS   -> ~/Library/Logs/Shazify
      linux   -> $XDG_STATE_HOME/shazify/logs (defaults to ~/.local/state)
    """
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA", os.path.expanduser("~"))
        path = os.path.join(base, "Shazify", "logs")
    elif sys.platform == "darwin":
        path = os.path.join(os.path.expanduser("~"), "Library", "Logs", "Shazify")
    else:
        base = os.environ.get(
            "XDG_STATE_HOME", os.path.join(os.path.expanduser("~"), ".local", "state")
        )
        path = os.path.join(base, "shazify", "logs")
    return path


def log_file_path() -> str:
    """Absolute path of the current log file (used by the 'open logs' action)."""
    return os.path.join(_log_dir(), "shazify.log")


def setup_logging() -> str:
    """Configure file logging once; return the log file path.

    Rotating handler caps disk use at ~6MB total (1MB x 5 backups) so logs are
    diagnostic, never bloat. Idempotent: safe to call more than once. The line
    format is deliberately dense (timestamp, level, function:line) so a single
    log pasted into an issue is enough to pinpoint where a download went wrong.
    A session header records the environment every launch.
    """
    if any(getattr(h, "_shazify", False) for h in log.handlers):
        return log_file_path()

    path = log_file_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    handler = RotatingFileHandler(
        path, maxBytes=1_000_000, backupCount=5, encoding="utf-8", delay=True
    )
    handler._shazify = True  # tag so we don't double-attach on re-call
    handler.setFormatter(
        logging.Formatter(
            "%(asctime)s %(levelname)-7s [%(funcName)s:%(lineno)d] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )
    # default INFO stays lean (scales with failures, not track count); set
    # SHAZIFY_DEBUG=1 to get the full per-track + yt-dlp trail for hard cases.
    level = logging.DEBUG if os.environ.get("SHAZIFY_DEBUG") else logging.INFO
    log.setLevel(level)
    log.addHandler(handler)
    log.propagate = False

    try:
        ytdlp_ver = __import__("yt_dlp").version.__version__
    except Exception:
        ytdlp_ver = "?"
    log.info("==== shazify session start ====")
    log.info(
        "version=%s platform=%s python=%s yt-dlp=%s",
        __version__,
        f"{sys.platform}-{platform.machine()}",
        platform.python_version(),
        ytdlp_ver,
    )
    log.info("ffmpeg=%s", get_ffmpeg_path() or "(not found)")
    log.info("logs=%s level=%s", path, logging.getLevelName(level))
    _install_crash_handlers()
    return path


def _config_path() -> str:
    return os.path.join(_config_dir(), "config.json")


def _queue_path() -> str:
    return os.path.join(_config_dir(), "queue.json")


def _history_path() -> str:
    return os.path.join(_config_dir(), "history.json")


def load_config() -> dict:
    """Load persisted user config. Missing or corrupt file returns defaults.

    Every user setting is validated through the SETTINGS registry;
    star_prompt_shown / setup_completed / hotkey nudges are internal state."""
    import json

    defaults = {s.key: s.default for s in SETTINGS}
    defaults["version"] = 1
    defaults["star_prompt_shown"] = False
    defaults["setup_completed"] = False
    defaults["hotkey_accessibility_nudge_shown"] = False
    try:
        with open(_config_path(), encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return defaults
        for s in SETTINGS:
            if s.key in data:
                defaults[s.key] = s.coerce(data[s.key])
        for flag in (
            "star_prompt_shown",
            "setup_completed",
            "hotkey_accessibility_nudge_shown",
        ):
            if isinstance(data.get(flag), bool):
                defaults[flag] = data[flag]
        return defaults
    except (OSError, json.JSONDecodeError):
        return defaults


def save_config(config: dict) -> None:
    """Persist user config to disk. Best-effort, swallows IO errors."""
    import json

    tmp = None
    try:
        path = _config_path()
        # written beside the target and swapped in, so a crash or a full disk
        # mid-write leaves the previous file rather than half of a new one
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix="config-", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(config, f, indent=2)
        os.replace(tmp, path)
    except (OSError, TypeError, ValueError) as exc:
        log.warning("could not save config: %s", exc)
        if tmp:
            with contextlib.suppress(OSError):
                os.remove(tmp)


_UI_SCALE_ENV = "QT_SCALE_FACTOR"
_ui_scale_env_is_ours = False


def apply_ui_scale(scale: str) -> None:
    """Size the whole window, fonts included, from the saved setting.

    Qt reads QT_SCALE_FACTOR once, before QApplication exists, and multiplies
    it onto the system's scaling, so a change needs a relaunch. A value already
    in the environment wins, which is Qt's own convention.
    ref: https://doc.qt.io/qt-6/highdpi.html#environment-variable-reference
    """
    global _ui_scale_env_is_ours
    if os.environ.get(_UI_SCALE_ENV):
        log.info("ui scale: %s=%s from the environment", _UI_SCALE_ENV, os.environ[_UI_SCALE_ENV])
        return
    if scale not in SUPPORTED_UI_SCALES or scale == "100":
        return
    os.environ[_UI_SCALE_ENV] = f"{int(scale) / 100:g}"
    _ui_scale_env_is_ours = True
    log.info("ui scale: %s%%", scale)


def _current_ui_factor() -> float:
    """The factor this process runs at, 1 when none is set."""
    try:
        return float(os.environ.get(_UI_SCALE_ENV) or 1) or 1.0
    except ValueError:
        return 1.0


# Local-socket name for the menu-bar GUI. CLI commands never claim this.
GUI_SINGLE_INSTANCE_KEY = "shazify.gui"


def _ping_running_gui(key: str = GUI_SINGLE_INSTANCE_KEY) -> bool:
    """Tell an already-running Shazify window to come forward. True if one answered."""
    from PyQt6.QtNetwork import QLocalSocket

    sock = QLocalSocket()
    sock.connectToServer(key)
    if not sock.waitForConnected(250):
        return False
    sock.write(b"activate\n")
    sock.flush()
    sock.waitForBytesWritten(250)
    sock.disconnectFromServer()
    return True


def claim_gui_singleton(app, on_activate, key: str = GUI_SINGLE_INSTANCE_KEY) -> bool:
    """Keep one Shazify GUI alive. False means another instance owns the seat.

    Second launches ping the live window (restore/raise) and should exit.
    A crashed prior run leaves a stale server name; removeServer clears it.
    """
    from PyQt6.QtNetwork import QLocalServer

    if _ping_running_gui(key):
        return False

    QLocalServer.removeServer(key)
    server = QLocalServer(app)

    def _on_connection() -> None:
        client = server.nextPendingConnection()
        if client is None:
            return
        done = {"ok": False}

        def _finish() -> None:
            if done["ok"]:
                return
            done["ok"] = True
            with contextlib.suppress(Exception):
                client.readAll()
            with contextlib.suppress(Exception):
                on_activate()
            with contextlib.suppress(Exception):
                client.disconnectFromServer()

        client.readyRead.connect(_finish)
        # Connection alone is enough to wake; don't wait on payload.
        QTimer.singleShot(0, _finish)

    server.newConnection.connect(_on_connection)
    if server.listen(key):
        # Keep the server for the process lifetime (parented to the app).
        app._shazify_gui_singleton = server  # noqa: SLF001
        return True

    # Lost a race to another cold start — hand off to the winner if we can.
    if _ping_running_gui(key):
        return False
    log.warning("single-instance listen failed (%s); continuing anyway", server.errorString())
    return True


def _relaunch_command() -> tuple[str, list[str]]:
    """This same app, started again: the frozen binary, or python on the script."""
    if getattr(sys, "frozen", False):
        return sys.executable, []
    return sys.executable, [os.path.abspath(sys.argv[0])]


def relaunch_app() -> bool:
    """Start a fresh, detached instance of the app; the caller quits this one."""
    from PyQt6.QtCore import QProcess, QProcessEnvironment

    program, args = _relaunch_command()
    proc = QProcess()
    proc.setProgram(program)
    proc.setArguments(args)
    proc.setWorkingDirectory(os.getcwd())
    env = QProcessEnvironment.systemEnvironment()
    # the factor this process set for itself must not pin the next one to it
    if _ui_scale_env_is_ours:
        env.remove(_UI_SCALE_ENV)
    if getattr(sys, "frozen", False):
        # a onefile build spawned from itself is a worker sharing the parent's unpacked
        # files, which the parent deletes on exit; this makes it a fresh instance instead
        # ref: https://pyinstaller.org/en/stable/common-issues-and-pitfalls.html
        env.insert("PYINSTALLER_RESET_ENVIRONMENT", "1")
        # the bootloader put its unpack dir first on the library path; hand back the original
        for key in ("LD_LIBRARY_PATH", "LIBPATH"):
            if env.contains(f"{key}_ORIG"):
                env.insert(key, env.value(f"{key}_ORIG"))
            else:
                env.remove(key)
    proc.setProcessEnvironment(env)
    ok, _pid = proc.startDetached()
    if not ok:
        log.warning("relaunch failed: %s %s", program, args)
    return ok


GITHUB_REPO = "mohmedi-reza/shazify-spotify-downloader"
AUTHOR_URL = "https://github.com/mohmedi-reza"
_LATEST_RELEASE_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
_RELEASES_PAGE = f"https://github.com/{GITHUB_REPO}/releases/latest"


def _parse_version(s: str) -> tuple:
    """'v2.0.13' / '2.0.13' / '2.0.13-beta' -> (2, 0, 13). Stops at the first non-int part."""
    parts = []
    for chunk in (s or "").strip().lstrip("vV").split("."):
        num = ""
        for ch in chunk:
            if ch.isdigit():
                num += ch
            else:
                break
        if not num:
            break
        parts.append(int(num))
    return tuple(parts)


def _is_newer_version(latest: str, current: str) -> bool:
    """True if latest is a strictly newer release than current (numeric, not lexical)."""
    lv, cv = _parse_version(latest), _parse_version(current)
    return bool(lv) and lv > cv


def _check_for_update(current: str, timeout: int = 5):
    """Return (latest_version, release_url) if a newer release exists, else None.

    Fail-silent (returns None) on any network/parse error so launch is never
    blocked or crashed by the check.
    """
    try:
        r = requests.get(
            _LATEST_RELEASE_API,
            timeout=timeout,
            headers={"Accept": "application/vnd.github+json"},
        )
        if r.status_code != 200:
            log.debug("update check: github api returned %s", r.status_code)
            return None
        data = r.json()
        tag = data.get("tag_name") or ""
        url = data.get("html_url")
        # the toast hands this to the browser: only ever a page of this repository
        if not (isinstance(url, str) and url.startswith(f"https://github.com/{GITHUB_REPO}/")):
            url = _RELEASES_PAGE
        if _is_newer_version(tag, current):
            return (tag.lstrip("vV"), url)
        log.debug("update check: on latest (%s, newest %s)", current, tag or "?")
        return None
    except Exception as exc:  # network/parse must never disrupt launch
        log.debug("update check skipped: %s", exc)
        return None


class UpdateCheckThread(QThread):
    """Runs _check_for_update off the UI thread and signals if a release is newer."""

    update_available = pyqtSignal(str, str)  # (latest_version, release_url)

    def __init__(self, current_version: str):
        super().__init__()
        self._current = current_version

    def run(self):
        result = _check_for_update(self._current)
        if result:
            self.update_available.emit(result[0], result[1])


# Clients for the retry attempt, as a set rather than a preference list:
# android/ios expose streams the default path may not, and tv/web_safari
# supply an alternative URL when those return 403. The combination is what
# recovers a track - measured per client, each alone fails on videos the
# set handles, and yt-dlp's own defaults 403 on some of them too. Kept
# deliberately, not by inertia; validated below so a retired client can't
# rot into a hard failure, and exercised end to end by the youtube_retry
# check in scripts/check_api_status.py.
_RETRY_CLIENTS = ("android", "ios", "tv", "web_safari")


def _retry_player_clients() -> tuple[str, ...]:
    """_RETRY_CLIENTS filtered to the clients yt-dlp still ships.

    YouTube retires client names and yt-dlp follows; naming a dead one is a
    hard extractor error, so unknown names are dropped with a warning that
    says which. Everything dropping out means the retry falls back to
    yt-dlp's maintained defaults, which is degraded but never broken.
    """
    try:
        from yt_dlp.extractor.youtube._base import INNERTUBE_CLIENTS
    except Exception:
        # table moved: our names are still the best guess we have
        log.debug("yt-dlp client table not introspectable; using retry clients unvalidated")
        return _RETRY_CLIENTS
    live = tuple(name for name in _RETRY_CLIENTS if name in INNERTUBE_CLIENTS)
    retired = [name for name in _RETRY_CLIENTS if name not in INNERTUBE_CLIENTS]
    if retired:
        log.warning("retry clients no longer shipped by yt-dlp, dropped: %s", retired)
    if not live:
        log.warning("no retry clients survive; retry now uses yt-dlp's defaults")
    return live


# arabic-script letter forms that spell the same word but survive NFKD (hamza seats
# don't: NFKD already splits those). ref: lucene's ArabicNormalizer and PersianNormalizer
_ARABIC_SCRIPT_FOLDS = str.maketrans(
    {
        "\u0671": "\u0627",  # alef wasla -> alef
        "\u0649": "\u064a",  # alef maksura -> yeh
        "\u06cc": "\u064a",  # farsi yeh -> yeh
        "\u06d2": "\u064a",  # yeh barree -> yeh
        "\u0629": "\u0647",  # teh marbuta -> heh
        "\u06c0": "\u0647",  # heh with yeh above -> heh
        "\u06c1": "\u0647",  # heh goal -> heh
        "\u06a9": "\u0643",  # keheh -> kaf
        "\u0640": None,  # tatweel
    }
)


# words that make an upload a different recording of the song it is titled after. one
# only counts against a candidate when the spotify title and artists don't use it themselves
_OTHER_CUT_WORDS = (
    "instrumental|inst|karaoke|off vocal|acapella|a cappella|cover|remix|mashup|"
    "live|ao vivo|en vivo|en directo|concert|acoustic|acustic[oa]|unplugged|piano|"
    "sped up|speed up|slowed|nightcore|reverb|8d|\\d+d audio|bass ?boosted|reaction|tutorial|"
    "(?:chinese|english|japanese|korean|spanish) ver(?:sion)?"
)
_OTHER_CUT_RE = re.compile(rf"(?<!\w)(?:{_OTHER_CUT_WORDS})(?!\w)")
# spellings of one marker, so "Ao Vivo" on spotify and "(Live)" on youtube agree
_OTHER_CUT_ALIASES = {
    "inst": "instrumental",
    "a cappella": "acapella",
    "ao vivo": "live",
    "en vivo": "live",
    "en directo": "live",
    "acustico": "acoustic",
    "acustica": "acoustic",
    "speed up": "sped up",
}


class MusicScraper(QThread):
    PlaylistCompleted = pyqtSignal(str)
    PlaylistID = pyqtSignal(str)
    song_Album = pyqtSignal(str)
    song_meta = pyqtSignal(dict)
    add_song_meta = pyqtSignal(dict)
    count_updated = pyqtSignal(int)
    dlprogress_signal = pyqtSignal(int)
    Resetprogress_signal = pyqtSignal(int)
    resume_skipped = pyqtSignal(int)  # manifest-resumed tracks never reach song_meta
    error_signal = pyqtSignal(str)  # Signal for error messages to UI
    # Soft status line (e.g. auto closest-match recovery) — not a failure.
    status_hint = pyqtSignal(str)
    # Fired once when YouTube's bot gate refuses the whole network; UI shows a fix dialog.
    youtube_gate_signal = pyqtSignal(str)

    # Max concurrent track downloads. 4 is the measured sweet spot:
    # linear speedup through 4, diminishing returns past 6 (CPU-bound ffmpeg).
    MAX_WORKERS = 4

    def __init__(
        self,
        cancel_event: threading.Event | None = None,
        *,
        audio_format: str = "mp3",
        audio_quality: str = "192",
        include_track_number: bool = False,
        artist_first: bool = False,
        title_only: bool = False,
        sample_rate: str = "auto",
        loose_match: bool = False,
        fetch_lyrics: bool = False,
        cookies_file: str | None = None,
        cookies_from_browser: str | None = None,
    ):
        super().__init__()
        self.counter = 0  # Initialize counter to zero
        self.session = requests.Session()
        self.spotifydown_api = None
        self._cancel_event = cancel_event or threading.Event()
        self._failed_tracks: list[str] = []  # Track failed downloads
        # Output options. audio_format must be a key of SUPPORTED_FORMATS;
        # audio_quality only applies to lossy formats (mp3/m4a/opus).
        self.audio_format = audio_format if audio_format in SUPPORTED_FORMATS else "mp3"
        self.audio_quality = audio_quality if audio_quality in SUPPORTED_QUALITIES else "192"
        self.include_track_number = bool(include_track_number)
        self.artist_first = bool(artist_first)
        self.title_only = bool(title_only)
        self.sample_rate = sample_rate if sample_rate in SUPPORTED_SAMPLE_RATES else "auto"
        # opt-in: when strict title/artist matching fails, fall back to the
        # duration-closest youtube result (recovers cross-script matches);
        # off by default so the wrong-audio safeguard (#52) stays the default.
        self.loose_match = bool(loose_match)
        # opt-in: artist + title are sent to lrclib.net to embed the lyrics
        self.fetch_lyrics = bool(fetch_lyrics)
        self.cookies_file = os.path.expanduser(cookies_file) if cookies_file else None
        browser = (cookies_from_browser or "").strip().lower() or None
        self.cookies_from_browser = browser
        self._cookies_text = None
        self._js_runtime = None
        if self.cookies_from_browser or self.cookies_file:
            self._js_runtime = find_js_runtime()
            log.info(
                "youtube cookies: %s, js runtime: %s",
                f"browser={self.cookies_from_browser}"
                if self.cookies_from_browser
                else f"file={self.cookies_file}",
                self._js_runtime,
            )
        if self.cookies_file and not self.cookies_from_browser:
            # read once here, on the caller's thread: loading redirects stderr
            try:
                self._cookies_text = _cookies_text(self.cookies_file)
            except Exception as exc:
                log.error("youtube cookies unreadable, running without them: %s", exc)
                self.cookies_file = None
        self._counter_lock = threading.Lock()
        self._failed_lock = threading.Lock()
        self._filename_lock = threading.Lock()
        self._manifest_lock = threading.Lock()
        self._manifest_path: str | None = None
        self._manifest_owners: dict[str, str] = {}
        # youtube blocks per-IP, so it hits every track at once; say it once
        # rather than 300 times, and say what it actually means
        self._network_blocked = False
        self._in_flight_files: set[str] = set()
        # Set to True during parallel playlist downloads so workers can suppress
        # per-track UI noise (label flicker, thumbnail spam, progress bar jitter)
        # that only makes sense for a single active download.
        self._parallel_mode = False
        self._total_tracks = 0

    def is_cancelled(self) -> bool:
        """Check if cancellation has been requested."""
        return self._cancel_event.is_set()

    @contextlib.contextmanager
    def _youtube(self, opts: dict):
        """YoutubeDL for one request, with the user's cookies when set."""
        name, path = self._js_runtime or ("deno", None)
        runtimes = {name: {"path": path}} if path else ({name: {}} if self._js_runtime else {})
        if self.cookies_from_browser:
            # Live browser cookies beat a stale cookies.txt export.
            with YoutubeDL(
                {
                    **opts,
                    "cookiesfrombrowser": (self.cookies_from_browser,),
                    "js_runtimes": runtimes or {},
                }
            ) as ydl:
                yield ydl
            return
        if not self.cookies_file:
            # no js runtime: anonymous requests keep yt-dlp's js-less client set
            with YoutubeDL({**opts, "js_runtimes": {}}) as ydl:
                yield ydl
            return
        # yt-dlp rewrites its cookie file on close and workers run in parallel,
        # so each request gets a private copy and the user's file is only read
        fd, copy = tempfile.mkstemp(prefix="shazify-cookies-", suffix=".txt")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(self._cookies_text)
            with YoutubeDL({**opts, "cookiefile": copy, "js_runtimes": runtimes}) as ydl:
                yield ydl
        finally:
            with contextlib.suppress(OSError):
                os.remove(copy)

    _BLOCK_MARKERS = ("sign in to confirm", "not a bot", "confirm you're not a bot")
    # yt-dlp's wording for a failure of this one upload (region block, removal, private,
    # members-only, age gate), where another result for the same song may still play
    _GONE_MARKERS = (
        "unavailable",
        "not available",
        "isn't available",
        "in your country",
        "private video",
        "removed",
        "members-only",
        "confirm your age",
    )
    _MAX_GONE_UPLOADS = 3

    @classmethod
    def _upload_is_gone(cls, reason: str) -> bool:
        text = (reason or "").lower().replace("\u2019", "'")
        return any(marker in text for marker in cls._GONE_MARKERS)

    def _note_if_network_blocked(self, reason: str) -> None:
        """Emit one plain-language notice the first time YouTube gates us.

        The gate is applied to the whole network, so without this every track
        fails with its own generic message and the real cause never surfaces.
        """
        text = (reason or "").lower().replace("\u2019", "'")
        if not any(m in text for m in self._BLOCK_MARKERS):
            return
        with self._failed_lock:
            if self._network_blocked:
                return
            self._network_blocked = True
        msg = youtube_gate_fix_message(
            cookies_file=self.cookies_file,
            cookies_from_browser=self.cookies_from_browser,
        )
        if self.cookies_from_browser or self.cookies_file:
            log.error("youtube is gating this network even with cookies; they are likely stale")
        else:
            log.error("youtube is gating this network (bot check); downloads cannot proceed")
        self.error_signal.emit(msg.split("\n\n", 1)[0])
        self.youtube_gate_signal.emit(msg)

    def _get_user_friendly_error(self, error: Exception, track_title: str = "") -> str:
        """Convert exception to user-friendly error message."""
        if isinstance(error, RateLimitError):
            return "Rate limited by Spotify - waiting..."
        if isinstance(error, NetworkError):
            return "Network error - retrying..."
        if isinstance(error, ContentUnavailableError):
            return str(error)
        if isinstance(error, ExtractionError):
            return f"Could not access '{track_title}' - may be unavailable"
        if any(m in str(error).lower() for m in self._BLOCK_MARKERS):
            return f"YouTube blocked this network - '{track_title}' skipped"
        if "HTTP Error 429" in str(error):
            return "YouTube rate limit - waiting..."
        error_text = str(error).lower()
        if (
            "no video formats" in error_text
            or "no playable audio source" in error_text
            or "unavailable" in error_text
        ):
            return (
                f"Could not find a matching YouTube upload for '{track_title}' "
                "(tried closest match). Enable YouTube cookies in Settings if this keeps happening."
            )
        # Keep enough of the raw reason for the status banner (it wraps now).
        detail = str(error).strip()
        if len(detail) > 180:
            detail = detail[:177] + "…"
        return f"Download error for '{track_title}': {detail}"

    def ensure_spotifydown_api(self):
        if self.spotifydown_api is None:
            self.spotifydown_api = PlaylistClient(session=self.session)
        return self.spotifydown_api

    def sanitize_text(self, text):
        """Sanitize text for filename usage."""
        return sanitize_filename(text, allow_spaces=True)

    def _compose_filename(self, sanitized_title, sanitized_artists, track_num=None, disambig=None):
        """Filename from the naming settings (#77, #91). Parts arrive
        sanitized, so composition can't change path safety. disambig is a
        track id appended when two tracks resolve to the same name."""
        if self.title_only:
            # a title that sanitizes to nothing falls back rather than yield ".mp3"
            stem = sanitized_title or sanitized_artists or "track"
        elif self.artist_first:
            stem = f"{sanitized_artists} - {sanitized_title}"
        else:
            stem = f"{sanitized_title} - {sanitized_artists}"
        if disambig:
            stem = f"{stem} [{disambig}]"
        fmt = self.audio_format if self.audio_format in SUPPORTED_FORMATS else "mp3"
        ext = SUPPORTED_FORMATS[fmt]["ext"]
        if self.include_track_number and track_num is not None:
            return f"{track_num:02d}. {stem}.{ext}"
        return f"{stem}.{ext}"

    def format_playlist_name(self, metadata: PlaylistInfo):
        owner = metadata.owner or "Spotify"
        return f"{metadata.name} - {owner}".strip(" -")

    def prepare_playlist_folder(self, base_folder, playlist_name):
        os.makedirs(base_folder, exist_ok=True)
        # Same cross-platform sanitizer as track files (windows reserved
        # chars/device names, posix rules - see sanitize_filename's doc refs).
        safe_name = sanitize_filename(playlist_name)
        if not safe_name or safe_name == "Unknown":
            safe_name = "Shazify Playlist"
        playlist_folder = os.path.join(base_folder, safe_name)
        # If the ascii-allowlist-era folder name ("Name  Owner") exists, keep
        # using it so re-runs resume there instead of orphaning the manifest (#40).
        legacy_name = "".join(
            ch for ch in playlist_name if ch.isalnum() or ch in (" ", "_")
        ).strip()
        legacy_folder = os.path.join(base_folder, legacy_name)
        if legacy_name and legacy_name != safe_name and os.path.isdir(legacy_folder):
            playlist_folder = legacy_folder
        try:
            os.makedirs(playlist_folder, exist_ok=True)
        except OSError:
            log.error("could not create playlist folder %r", playlist_folder, exc_info=True)
            raise
        return playlist_folder

    @staticmethod
    def _widen_search(search_query: str) -> str:
        """Search several YouTube results instead of only the top hit.

        A track's #1 result can be region-locked or removed; `ytsearch1`
        fails the whole download in that case (closes #42). Widening to
        `ytsearch5` lets yt-dlp skip unavailable results and download the
        first one that actually plays.
        """
        if search_query.startswith("ytsearch1:"):
            return "ytsearch5:" + search_query[len("ytsearch1:") :]
        return search_query

    @staticmethod
    def _simplify_search(search_query: str) -> str:
        """Strip parenthetical/bracketed qualifiers for a looser fallback.

        Hyper-specific titles (classical works like `(Wiegenlied, Op. 49,
        No. 4)`, tone tracks like `(528 Hz)`) can return zero YouTube
        matches. Dropping the qualifiers widens the net on a second attempt.
        Returns the original query unchanged if there is nothing to strip.
        """
        _, sep, terms = search_query.partition(":")
        if not sep:
            terms = search_query
        stripped = re.sub(r"[\(\[\{].*?[\)\]\}]", " ", terms)
        stripped = re.sub(r"\s+", " ", stripped).strip()
        if not stripped or stripped == terms.strip():
            return search_query
        return f"ytsearch5:{stripped}"

    # Max spotify-vs-youtube length gap to count as the same recording; the
    # top hit is often the music video or an extended cut.
    _DURATION_TOLERANCE_S = 7

    # Wider bound for the title+duration combined check: right title but >30s
    # off means remix/live/extended - fail loudly rather than ship it.
    _DURATION_TOLERANCE_S_WIDE = 30

    @staticmethod
    def _normalize_title(s: str | None) -> str:
        """Lowercase, strip diacritics, drop bracketed segments + `feat./ft.`
        tails, collapse to word characters + spaces (any script). Used on
        BOTH sides of title comparison.

        Critically: this does NOT split on ` - ` because YouTube titles
        commonly use the `Artist - Song` convention; splitting would turn
        "The Weeknd - Blinding Lights" into just "The Weeknd" and lose the
        song name. Spotify-side variant stripping (`Title - Remastered`)
        is handled separately in `_spotify_title_core`.
        """
        if not s:
            return ""
        import unicodedata

        s = s.translate(_ARABIC_SCRIPT_FOLDS)
        # NFKD + drop combining marks: "Café" -> "Cafe", "أ" -> "ا"
        s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
        # every script's decimal digits compare as ascii: "٢٠٢٦", "۲۰۲۶", "२०२६" -> "2026"
        s = "".join(
            str(unicodedata.decimal(c)) if c.isdecimal() and not c.isascii() else c for c in s
        )
        s = s.lower()
        s = re.sub(r"\([^)]*\)", " ", s)  # "Hello (Remix)" -> "Hello "
        s = re.sub(r"\[[^\]]*\]", " ", s)  # "Hello [Edit]" -> "Hello "
        s = re.sub(r"\b(feat\.?|ft\.?)\s+.*$", "", s, flags=re.IGNORECASE)
        # Strip apostrophes BEFORE the general punctuation->space step so
        # "I'm" becomes "im" not "i m".
        s = s.replace("'", "").replace("’", "")
        # Keep letters/digits/marks from ANY script (#77). Category M is
        # load-bearing: indic/thai vowel signs are combining-class-0 marks,
        # and dropping them collapses distinct words ("दिल"/"दाल").
        s = "".join(
            ch if (ch.isspace() or unicodedata.category(ch)[0] in "LNM") else " " for ch in s
        )
        s = re.sub(r"\s+", " ", s).strip()
        return s

    @staticmethod
    def _spotify_title_core(s: str | None) -> str:
        """Drop the ` - Variant` suffix Spotify adds to differentiate releases.

        Examples:
            "Bohemian Rhapsody - Remastered 2011" -> "Bohemian Rhapsody"
            "Hello - Live"                        -> "Hello"
            "Sweet Disposition - Remix Edit"      -> "Sweet Disposition"
            "Take-Off"                            -> "Take-Off" (literal hyphen, no spaces)
            "Mi Gente"                            -> "Mi Gente"

        Only applied to the Spotify-side title before fuzzy comparison so
        a YouTube upload titled just "Bohemian Rhapsody" still matches.
        Don't apply this to YouTube titles - they use ` - ` for
        `Artist - Song` and the strip would lose the song name.
        """
        if not s:
            return ""
        return s.split(" - ", 1)[0]

    @staticmethod
    def _other_cut_words(text: str | None) -> set[str]:
        """The other-cut markers a title carries, brackets included ("(Inst.)" -> {"inst"})."""
        import unicodedata

        folded = "".join(
            c for c in unicodedata.normalize("NFKD", text or "") if not unicodedata.combining(c)
        ).lower()
        found = _OTHER_CUT_RE.findall(re.sub(r"[\W_]+", " ", folded))
        return {_OTHER_CUT_ALIASES.get(word, word) for word in found}

    @classmethod
    def _names_other_cut(
        cls, yt_title: str | None, expected_title: str | None, expected_artists: str | None
    ) -> bool:
        """True when the upload says it is a cover, live take, instrumental, sped-up edit
        or the like and the Spotify track does not. Such an upload shares the title, the
        artist and often the exact length, so nothing after this gate can tell it apart."""
        own = cls._other_cut_words(f"{expected_title or ''} {expected_artists or ''}")
        return bool(cls._other_cut_words(yt_title) - own)

    @classmethod
    def _channel_is_artist(cls, entry: dict, artist_tokens: list[str]) -> bool:
        """True when the upload's channel is one of the track's artists.

        Art tracks ("Artist - Topic") and an artist's own channel title an
        upload with the song name alone, so the title can't carry the artist.
        Whole names only: the channel's words must contain the artist's words
        in order, or equal them with the spaces dropped ("johnlennon",
        "TheWeekndVEVO"). A substring would let "sia" match "asia music".
        """
        words = cls._normalize_title(entry.get("channel") or entry.get("uploader")).split()
        squeezed = "".join(words).removesuffix("vevo")
        for artist in artist_tokens:
            name = artist.split()
            if not name:
                continue
            if any(words[i : i + len(name)] == name for i in range(len(words) - len(name) + 1)):
                return True
            if "".join(name) == squeezed:
                return True
        return False

    @classmethod
    def _title_plausibly_matches(cls, yt_title: str | None, expected_title: str | None) -> bool:
        """True when the YouTube candidate's title could reasonably be the
        Spotify track. The Spotify side gets its variant suffix dropped
        first so "Hello - Live" matches a plain "Hello" upload; the YouTube
        side is normalized as-is (its ` - ` is usually `Artist - Song`).
        Substring match for titles >= 4 chars, word-boundary match for
        shorter ones (so a single-letter song name like "i" doesn't match
        every YouTube video)."""
        yt = cls._normalize_title(yt_title)
        target = cls._normalize_title(cls._spotify_title_core(expected_title))
        if not target or not yt:
            return False
        if len(target) >= 4:
            return target in yt
        return target in yt.split()

    def _select_youtube_match(
        self,
        search_query,
        expected_duration_s,
        expected_title=None,
        expected_artists=None,
        exclude=(),
    ):
        """Return the best YouTube watch URL for a search, or None.

        Selection policy (closes #52):
          1. Filter to candidates whose title plausibly matches the Spotify
             track title (substring / word match on a normalized form) and
             does not name another cut of it (cover, live, instrumental...).
             Rules out the failure mode where YouTube's top hit is a
             DIFFERENT track by the SAME artist with a similar duration -
             e.g. searching "Mi Gente DJ Goja audio" returns "Dj Goja -
             Mi Chico" at the top, only ~2s off the real Mi Gente, and the
             prior pure-duration matcher would happily pick it and write
             Mi Gente metadata onto Mi Chico audio.
          2. Require an artist too, in the YouTube title or as the channel
             that uploaded it, and return None if none does. Artists written
             only in non-latin script skip this gate, since YouTube usually
             romanizes them.
          3. Among the resulting pool, pick the duration-closest if duration
             is known, but reject the whole result if even the best
             candidate's duration is >30s off the Spotify track - that means
             the closest title-matching upload is a remix / live cover /
             extended edit, and shipping a 5-minute remix under a 2-minute
             track's metadata still corrupts the library.
          4. If no candidate's title passes, return None. The caller treats
             that as "not found on YouTube" - strictly better than shipping
             the wrong audio under the right cover. With loose_match on, the
             None of steps 2 and 4 becomes _loose_pick's duration-closest result.

        `expected_title` + `expected_artists` are optional so legacy callers
        that haven't been updated still work via the older trust-the-top-
        hit-unless-duration-is-clearly-off policy.
        """
        select_opts = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "extract_flat": True,
            "ignoreerrors": True,
            "retries": 5,
            "socket_timeout": 15,
            "concurrent_fragment_downloads": 4,
        }
        log.debug(
            "yt search: query=%r title=%r artists=%r dur=%ss",
            search_query,
            expected_title,
            expected_artists,
            expected_duration_s,
        )
        try:
            with self._youtube(select_opts) as ydl:
                info = ydl.extract_info(search_query, download=False)
        except Exception as exc:
            # The single most useful log line for triage: a real exception here
            # (bot-challenge, SSL, network, region block) is otherwise invisible
            # because the caller only ever sees "not found on YouTube".
            log.warning("yt search raised %s: %s", type(exc).__name__, str(exc)[:300])
            return None
        entries = [e for e in (info or {}).get("entries", []) if e and e.get("id")]
        if exclude:
            # uploads that already proved unplayable here; nothing left is not a search failure
            entries = [e for e in entries if e["id"] not in exclude]
            if not entries:
                return None
        if not entries:
            # Empty results with no exception is the classic bot-block / rate-limit
            # / region signature. Distinct from "found results but filtered out".
            log.warning(
                "yt search returned 0 entries for %r (bot-block/network/region?)", search_query
            )
            return None
        log.debug("yt search returned %d entries", len(entries))

        if expected_title:
            title_ok = [
                e
                for e in entries
                if self._title_plausibly_matches(e.get("title"), expected_title)
                and not self._names_other_cut(e.get("title"), expected_title, expected_artists)
            ]
            if not title_ok:
                log.info(
                    "title filter rejected all %d candidates for %r (e.g. %r)",
                    len(entries),
                    expected_title,
                    (entries[0].get("title") if entries else None),
                )
                if self.loose_match:
                    return self._loose_pick(entries, expected_duration_s)
                return None

            # Require an artist alongside the song name, in the YouTube title
            # or as the channel that uploaded it: rejects right-title-wrong-
            # uploader remixes. Prefer not-found over wrong audio (#52).
            # Title-only when no artists are known.
            pool = title_ok
            if expected_artists:
                # Split on collaboration separators BEFORE normalizing -
                # normalization eats commas, which would collapse the
                # multi-artist string into one unmatchable token.
                raw_tokens = re.split(
                    r"[,&]+|\s+(?:feat\.?|ft\.?)\s+",
                    expected_artists,
                    flags=re.IGNORECASE,
                )
                artist_tokens = [self._normalize_title(t) for t in raw_tokens]
                artist_tokens = [t for t in artist_tokens if t]
                # Tiny tokens ("NO.", "X", "U2" after normalize→"u2" is ok at 2
                # letters for brands, but 1–2 char noise like "no"/"a" rejects
                # every upload that doesn't literally contain them).
                meaningful = [t for t in artist_tokens if len(t) >= 3]
                if artist_tokens and not meaningful:
                    log.info(
                        "artist gate skipped: tokens too short in %r, falling back to title-only",
                        expected_artists,
                    )
                    pool = title_ok
                elif meaningful:
                    artist_tokens = meaningful
                    pool = [
                        e
                        for e in title_ok
                        if any(
                            artist in self._normalize_title(e.get("title") or "")
                            for artist in artist_tokens
                        )
                        or self._channel_is_artist(e, artist_tokens)
                    ]
                    if not pool and not any(re.search(r"[a-z0-9]", t) for t in artist_tokens):
                        # Native-script artists usually appear romanized on
                        # YouTube, so an all-non-latin token set would reject
                        # everything; fall back to title-only.
                        log.info(
                            "artist gate skipped: no latin token in %r, falling back to title-only",
                            expected_artists,
                        )
                        pool = title_ok
                    if not pool:
                        log.info(
                            "artist filter rejected all %d title-matches (artists=%r)",
                            len(title_ok),
                            expected_artists,
                        )
                        if self.loose_match:
                            return self._loose_pick(title_ok, expected_duration_s)
                        return None

            chosen = pool[0]
            if expected_duration_s:
                timed = [e for e in pool if e.get("duration")]
                if timed:
                    chosen = min(timed, key=lambda e: abs(e["duration"] - expected_duration_s))
                    # Right title+artist but wildly wrong duration = live
                    # cover / extended mix; still the wrong audio to ship.
                    off = abs(chosen["duration"] - expected_duration_s)
                    if off > self._DURATION_TOLERANCE_S_WIDE:
                        log.info(
                            "closest candidate duration off by %.0fs (>%ss), rejecting",
                            off,
                            self._DURATION_TOLERANCE_S_WIDE,
                        )
                        if self.loose_match:
                            return self._loose_pick(pool, expected_duration_s)
                        return None
            log.debug("selected youtube video %s", chosen["id"])
            return f"https://www.youtube.com/watch?v={chosen['id']}"

        # Legacy path - kept for any caller that hasn't been updated yet.
        chosen = entries[0]
        if expected_duration_s:
            top_duration = chosen.get("duration")
            top_off = top_duration is None or (
                abs(top_duration - expected_duration_s) > self._DURATION_TOLERANCE_S
            )
            if top_off:
                timed = [e for e in entries if e.get("duration")]
                if timed:
                    chosen = min(timed, key=lambda e: abs(e["duration"] - expected_duration_s))
        return f"https://www.youtube.com/watch?v={chosen['id']}"

    def _loose_pick(self, candidates, expected_duration_s):
        """Opt-in fallback (Settings: "use closest result if no match").

        When strict title/artist matching finds nothing, return the
        duration-closest candidate (or the top result if durations are
        missing). Recovers cross-script matches the ascii title filter can
        never make - e.g. a Latin Spotify title vs a Greek/Cyrillic/CJK
        youtube title. Trades the never-grab-the-wrong-audio guarantee for
        coverage, which is why the caller only reaches here when loose_match
        is on (off by default).
        """
        if not candidates:
            return None
        chosen = candidates[0]
        if expected_duration_s:
            timed = [e for e in candidates if e.get("duration")]
            if timed:
                chosen = min(timed, key=lambda e: abs(e["duration"] - expected_duration_s))
        log.warning("loose match (no confident title/artist match): selected %s", chosen["id"])
        return f"https://www.youtube.com/watch?v={chosen['id']}"

    def _pick_youtube_url(
        self,
        search_query,
        expected_duration_s=None,
        expected_title=None,
        expected_artists=None,
        exclude=None,
    ):
        """Strict match first; if that fails, auto-retry once with closest-match.

        Settings → Closest match stays the permanent preference. Per-track we
        still fall back so tracks like short titles ('Prime') don't die with a
        Settings tip the user has to click every time.
        """
        url = self._select_youtube_match(
            search_query,
            expected_duration_s,
            expected_title=expected_title,
            expected_artists=expected_artists,
            exclude=exclude,
        )
        if url or self.loose_match:
            return url

        # 1) title-only (artist gate can wipe the pool for odd Spotify credits)
        if expected_artists:
            url = self._select_youtube_match(
                search_query,
                expected_duration_s,
                expected_title=expected_title,
                expected_artists="",
                exclude=exclude,
            )
            if url:
                log.info(
                    "auto-recovered %r by dropping artist gate (%r)",
                    expected_title,
                    expected_artists,
                )
                return url

        # 2) closest YouTube result by duration (same as enabling Closest match)
        prev = self.loose_match
        self.loose_match = True
        try:
            url = self._select_youtube_match(
                search_query,
                expected_duration_s,
                expected_title=expected_title,
                expected_artists=expected_artists,
                exclude=exclude,
            )
        finally:
            self.loose_match = prev
        if url:
            log.warning(
                "auto closest-match recovered %r (strict filter found nothing)",
                expected_title,
            )
            try:
                self.status_hint.emit(
                    f"Closest match used for '{expected_title or 'track'}'"
                )
            except Exception:
                pass
        return url

    def download_track_audio(
        self,
        search_query,
        destination,
        expected_duration_s=None,
        expected_title=None,
        expected_artists=None,
    ):
        # Check for FFmpeg first
        ffmpeg_path = get_ffmpeg_path()
        if not ffmpeg_path:
            if sys.platform == "win32":
                instructions = "Install via: winget install Gyan.FFmpeg or choco install ffmpeg"
            elif sys.platform == "darwin":
                instructions = "Install via: brew install ffmpeg (macOS)"
            else:
                instructions = "Install via: apt install ffmpeg (Linux)"
            raise RuntimeError(f"FFmpeg not found! {instructions}")

        fmt = self.audio_format if self.audio_format in SUPPORTED_FORMATS else "mp3"
        ext = SUPPORTED_FORMATS[fmt]["ext"]
        is_lossy = SUPPORTED_FORMATS[fmt]["lossy"]

        base, _ = os.path.splitext(destination)
        # the name is literal text, not a template: "%(uploader)s" in a title must stay as is
        # ref: https://github.com/yt-dlp/yt-dlp#output-template
        output_template = base.replace("%", "%%") + ".%(ext)s"
        postprocessor = {
            "key": "FFmpegExtractAudio",
            "preferredcodec": fmt,
        }
        if is_lossy:
            postprocessor["preferredquality"] = self.audio_quality

        ydl_opts = {
            "format": "bestaudio/best",
            "quiet": True,
            "no_warnings": True,
            "outtmpl": output_template,
            "ffmpeg_location": ffmpeg_path,
            "retries": 5,
            "socket_timeout": 15,
            "concurrent_fragment_downloads": 4,
            "ignoreerrors": True,
            "postprocessors": [postprocessor],
        }
        if self.sample_rate != "auto" and fmt in ("mp3", "flac", "wav"):
            # "extractaudio" is the only key yt-dlp matches for this PP.
            # opus excluded (libopus is 48 kHz-only); m4a excluded (may
            # stream-copy aac, where ffmpeg silently drops -ar).
            ydl_opts["postprocessor_args"] = {"extractaudio": ["-ar", self.sample_rate]}

        expected_path = base + "." + ext

        # Widened query then a simplified fallback; success = an audio file
        # actually on disk, so an empty search fails loudly.
        queries = [self._widen_search(search_query)]
        fallback = self._simplify_search(search_query)
        if fallback not in queries:
            queries.append(fallback)

        # yt-dlp's maintained defaults first, then a different client family:
        # youtube bot-challenges per-IP and per-client, so a second family is
        # worth one retry. Never a pinned list - see _retry_player_clients.
        fallback_opts = dict(ydl_opts)
        retry_clients = _retry_player_clients()
        if retry_clients:
            fallback_opts["extractor_args"] = {"youtube": {"player_client": list(retry_clients)}}
        attempts = [("default", ydl_opts), ("fallback", fallback_opts)]

        # uploads that turned out to be blocked or removed for this user; the same
        # search usually holds another acceptable one
        gone: set[str] = set()
        for query in queries:
            while len(gone) < self._MAX_GONE_UPLOADS:
                video_url = self._pick_youtube_url(
                    query,
                    expected_duration_s,
                    expected_title=expected_title,
                    expected_artists=expected_artists,
                    exclude=gone,
                )
                if not video_url:
                    break
                upload_gone = False
                for label, opts in attempts:
                    # per-attempt bridge captures yt-dlp's own error even when
                    # ignoreerrors swallows it (no exception, no file)
                    ytlog = _YtdlpLog()
                    reason = ""
                    try:
                        with self._youtube({**opts, "logger": ytlog}) as ydl:
                            ydl.extract_info(video_url, download=True)
                    except Exception as exc:
                        reason = str(exc)
                        log.warning(
                            "download attempt (%s) failed for %s: %s",
                            label,
                            video_url,
                            reason[:300],
                        )
                    else:
                        if not os.path.exists(expected_path):
                            # the silent case: yt-dlp produced no file without
                            # raising; the bridge holds the real reason
                            reason = (ytlog.last_error or "no error reported by yt-dlp").strip()
                            log.warning(
                                "download attempt (%s) produced no file for %s: %s",
                                label,
                                video_url,
                                reason[:300],
                            )
                    if os.path.exists(expected_path):
                        if label != "default":
                            log.info("recovered via %s player clients", label)
                        return expected_path
                    self._note_if_network_blocked(reason)
                    upload_gone = upload_gone or self._upload_is_gone(reason)
                if not upload_gone:
                    break
                gone.add(video_url.rsplit("=", 1)[-1])
                log.info("%s is not playable here, trying the next acceptable result", video_url)

        log.debug("no playable audio landed for query set %r", queries)
        raise RuntimeError("no playable audio source found on YouTube for this track")

    def _download_one_track(self, track, playlist_folder_path, default_cover_url, track_num=0):
        """Download a single track. Runs inside a ThreadPoolExecutor worker.

        Returns None on success, the track title on failure (for _failed_tracks).
        Qt signals emitted here cross thread boundaries via queued connections,
        which is safe.

        In parallel mode (self._parallel_mode), per-track UI noise (song_meta
        preview, per-byte progress) is suppressed because those widgets are
        single-track and would flicker with N workers in flight. add_song_meta
        still fires so ID3 tags + cover art get written to every mp3.

        track_num (1-based) is passed through to song_meta so the ID3 TRCK
        frame can be populated for playlist ordering.
        """
        if self.is_cancelled():
            return None

        track_title = track.title
        artists = track.artists
        sanitized_title = self.sanitize_text(track_title)
        sanitized_artists = self.sanitize_text(artists)

        filename = self._compose_filename(sanitized_title, sanitized_artists, track_num)
        filepath = os.path.join(playlist_folder_path, cap_filename(filename))

        # Collision guard: distinct tracks can resolve to the same name
        # (always possible, likely under title_only), and parallel workers
        # racing os.path.exists would clobber each other. Claim under a lock;
        # if taken in-flight, on a case-folding filesystem, or on disk owned
        # by a different track per the manifest, suffix the track id.
        with self._filename_lock:
            claim = filepath.casefold()
            if claim in self._in_flight_files or self._file_belongs_to_other(filepath, track.id):
                log.info(
                    "filename collision: %r already claimed, suffixing track id %s",
                    os.path.basename(filepath),
                    track.id,
                )
                filename = self._compose_filename(
                    sanitized_title, sanitized_artists, track_num, disambig=track.id
                )
                filepath = os.path.join(playlist_folder_path, cap_filename(filename))
                claim = filepath.casefold()
            self._in_flight_files.add(claim)

        # Per-track enrichment: the playlist embed carries no per-track cover
        # url (the "all 300 songs have the same cover" report) and no album
        # at all (#104), so fetch /embed/track/{id} when any of them is
        # missing. ~100-300ms per track, overlapped by other workers in
        # parallel mode.
        cover_url = track.cover_url
        album_name = track.album or ""
        release_date = track.release_date or ""
        if (
            (not cover_url or not album_name or not release_date)
            and track.id
            and self.spotifydown_api is not None
            and not self.is_cancelled()
        ):
            try:
                enriched = self.spotifydown_api.get_track(track.id)
                if enriched:
                    if enriched.cover_url:
                        cover_url = enriched.cover_url
                    if not album_name and enriched.album:
                        album_name = enriched.album
                    if not release_date and enriched.release_date:
                        release_date = enriched.release_date
            except SpotifyDownAPIError as exc:
                log.debug("track enrichment failed for '%s': %s", track_title, exc)

        cover_url = cover_url or default_cover_url

        song_meta = {
            "title": track_title,
            "artists": artists,
            "album": album_name,
            "releaseDate": release_date,
            "cover": cover_url or "",
            "file": filepath,
            "trackNumber": track_num,
            "wantLyrics": self.fetch_lyrics,
        }

        # Preview panel shows whichever track most recently started; the
        # worker race is fine (better than a blank panel).
        self.song_meta.emit(dict(song_meta))

        try:
            if os.path.exists(filepath):
                self._record_in_manifest(track.id, filepath)
                self.add_song_meta.emit(song_meta)
                self._finish_track_ui(ok=True)
                return None

            search_query = f"ytsearch1:{track_title} {artists} audio"
            expected_dur = (track.duration_ms / 1000) if track.duration_ms else None
            try:
                final_path = self.download_track_audio(
                    search_query,
                    filepath,
                    expected_duration_s=expected_dur,
                    expected_title=track_title,
                    expected_artists=artists,
                )
            except Exception as error_status:
                error_msg = self._get_user_friendly_error(error_status, track_title)
                self.error_signal.emit(error_msg)
                # concise reason at WARNING (the per-attempt yt-dlp reason is
                # already logged above); full traceback only when verbose
                log.warning("track failed: '%s': %s", track_title, str(error_status)[:200])
                log.debug("track failure traceback for '%s'", track_title, exc_info=True)
                with self._failed_lock:
                    self._failed_tracks.append(track_title)
                self._finish_track_ui(ok=False)
                return track_title

            if not final_path or not os.path.exists(final_path):
                self.error_signal.emit(f"'{track_title}' - download failed")
                log.warning(
                    "track produced no audio file (no confident match or blocked): '%s'",
                    track_title,
                )
                with self._failed_lock:
                    self._failed_tracks.append(track_title)
                self._finish_track_ui(ok=False)
                return track_title

            self._record_in_manifest(track.id, final_path)
            song_meta["file"] = final_path
            self.add_song_meta.emit(song_meta)
            self._finish_track_ui(ok=True)
            return None
        finally:
            with self._filename_lock:
                self._in_flight_files.discard(filepath.casefold())

    def _finish_track_ui(self, ok: bool) -> None:
        """Update counter + progress bar after a track completes or fails."""
        self.increment_counter()
        if self._parallel_mode and self._total_tracks > 0:
            # Aggregate progress across all workers: show how many tracks are
            # done as a percentage. Avoids the N-workers-jittering-one-bar
            # problem where per-byte emits from 4 downloads make the bar jump.
            pct = int(self.counter / self._total_tracks * 100)
            self.dlprogress_signal.emit(min(pct, 100))
        elif ok:
            self.dlprogress_signal.emit(100)

    def _load_manifest(self, folder: str) -> set:
        """Load the set of track IDs already downloaded into `folder`.

        The manifest is a JSON-lines file inside the folder; each line is a
        `{"id", "file"}` record. Entries whose file is missing are ignored so
        a track the user deleted re-downloads. Returns the set of valid IDs
        and arms `_manifest_path` for incremental appends during this run.
        """
        import json

        path = os.path.join(folder, MANIFEST_FILENAME)
        self._manifest_path = path
        self._manifest_owners = {}
        done: set[str] = set()
        if not os.path.exists(path):
            return done
        try:
            with open(path, encoding="utf-8") as handle:
                for line in handle:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        record = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(record, dict):
                        continue
                    track_id = record.get("id")
                    filename = record.get("file")
                    if track_id and filename and os.path.exists(os.path.join(folder, filename)):
                        done.add(track_id)
                        self._manifest_owners[filename.casefold()] = track_id
        except OSError:
            return set()
        return done

    def _file_belongs_to_other(self, filepath: str, track_id) -> bool:
        """True when a file already at this path is a different track's per
        the manifest - a title collision across runs, not a resume hit (#91).
        An unmapped existing file stays a resume hit so crash recovery
        (files present, manifest lost) keeps skipping instead of re-downloading."""
        if not track_id or not os.path.exists(filepath):
            return False
        owner = self._manifest_owners.get(os.path.basename(filepath).casefold())
        return owner is not None and owner != track_id

    def _record_in_manifest(self, track_id, filepath: str) -> None:
        """Append a completed track to the manifest (thread-safe).

        Append-only JSON-lines so recording a track is O(1) regardless of how
        large the playlist is. Failures are swallowed: the manifest is an
        optimization for resuming, never a hard dependency of a download.
        """
        if not track_id or not self._manifest_path:
            return
        import json

        record = json.dumps({"id": track_id, "file": os.path.basename(filepath)})
        with self._manifest_lock:
            # keep the ownership map live so a same-title track later in this
            # run suffixes instead of mistaking the finished file for its own
            self._manifest_owners.setdefault(os.path.basename(filepath).casefold(), track_id)
            try:
                with open(self._manifest_path, "a", encoding="utf-8") as handle:
                    handle.write(record + "\n")
            except OSError:
                pass

    def scrape_playlist(self, spotify_playlist_link, music_folder):
        # Reset mutable state so repeat invocations on the same scraper
        # instance don't carry stale counters or failure lists.
        with self._counter_lock:
            self.counter = 0
        with self._failed_lock:
            self._failed_tracks.clear()
        with self._filename_lock:
            self._in_flight_files.clear()
        self._parallel_mode = False
        self._total_tracks = 0

        # A playlist or an album both flow through here. detect_spotify_url_type
        # returns ("playlist"|"album", id); albums reuse the same embed-parsing
        # path with the album embed endpoint (closes #38).
        content_type, playlist_id = detect_spotify_url_type(spotify_playlist_link)
        if content_type not in ("playlist", "album"):
            raise ValueError("Expected a playlist or album URL")
        self.PlaylistID.emit(playlist_id)

        # Bail before network work if stop was already clicked.
        if self.is_cancelled():
            self.PlaylistCompleted.emit("Download cancelled")
            return

        try:
            spotify_api = self.ensure_spotifydown_api()
        except SpotifyDownAPIError as exc:
            raise RuntimeError(str(exc)) from exc

        metadata = spotify_api.get_playlist_metadata(playlist_id, content_type=content_type)
        playlist_display_name = self.format_playlist_name(metadata)
        self.song_Album.emit(playlist_display_name)

        playlist_folder_path = self.prepare_playlist_folder(music_folder, playlist_display_name)
        with folder_lock(playlist_folder_path):
            # Resume support: skip tracks already downloaded in a previous run of
            # this folder before fetching their (rate-limited) metadata, so a huge
            # playlist can be finished across multiple sessions (closes #40).
            already_done = self._load_manifest(playlist_folder_path)
            if already_done:
                self.resume_skipped.emit(len(already_done))
                # Progress only — never error_signal (that poisons run success).
                self.status_hint.emit(
                    f"Resuming: skipping {len(already_done)} already-downloaded track(s)"
                )

            # Materialize the generator (not thread-safe; count also picks the
            # worker pool size). Cancel is checked between yields so huge
            # playlists abort mid-fetch instead of after the full window.
            expected_total = metadata.track_count or 0
            tracks: list = []
            for track in spotify_api.iter_playlist_tracks(
                playlist_id, content_type=content_type, skip_ids=already_done
            ):
                if self.is_cancelled():
                    break
                tracks.append(track)
                if expected_total and len(tracks) % 10 == 0:
                    self.status_hint.emit(
                        f"Fetching track metadata ({len(tracks)} of {expected_total})..."
                    )
            self._total_tracks = len(tracks)

            if self.is_cancelled():
                self.PlaylistCompleted.emit("Download cancelled")
                return

            # Everything was already on disk from a prior run — treat as success.
            if not tracks:
                skipped = len(already_done)
                log.info(
                    "%s scrape: nothing new to download (resume-skipped %d)",
                    content_type,
                    skipped,
                )
                if skipped:
                    self.counter = skipped
                    self.count_updated.emit(self.counter)
                self.PlaylistCompleted.emit("Download Complete!")
                return

            self.Resetprogress_signal.emit(0)

            # Small playlists don't benefit from parallelism. Keep 1 worker for
            # playlists under 3 tracks to preserve the single-track UI feel.
            worker_count = 1 if len(tracks) < 3 else min(self.MAX_WORKERS, len(tracks))
            self._parallel_mode = worker_count > 1

            log.info(
                "%s scrape: name=%r id=%s tracks=%d (resume-skipped %d) mode=%s workers=%d fmt=%s/%s naming=%s",
                content_type,
                playlist_display_name,
                playlist_id,
                len(tracks),
                len(already_done),
                "parallel" if self._parallel_mode else "sequential",
                worker_count,
                self.audio_format,
                self.audio_quality,
                "title-only"
                if self.title_only
                else ("artist-first" if self.artist_first else "default"),
            )

            # Canonical playlist position over enumerate order: spclient yields
            # in http-completion order on >100-track playlists (#51). Enumerate
            # only for albums/small playlists, which arrive already ordered.
            def _track_num_for(track, idx):
                return track.position if getattr(track, "position", None) else idx

            if worker_count == 1:
                for idx, track in enumerate(tracks, start=1):
                    if self.is_cancelled():
                        break
                    # Reset the per-track progress bar at the top of each iteration
                    # so the single-track UI behaves the way it always has.
                    self.Resetprogress_signal.emit(0)
                    self._download_one_track(
                        track,
                        playlist_folder_path,
                        metadata.cover_url,
                        track_num=_track_num_for(track, idx),
                    )
            else:
                try:
                    with concurrent.futures.ThreadPoolExecutor(
                        max_workers=worker_count
                    ) as executor:
                        futures = [
                            executor.submit(
                                self._download_one_track,
                                track,
                                playlist_folder_path,
                                metadata.cover_url,
                                _track_num_for(track, idx),
                            )
                            for idx, track in enumerate(tracks, start=1)
                        ]
                        for future in concurrent.futures.as_completed(futures):
                            if self.is_cancelled():
                                # Cancel remaining futures that haven't started
                                # yet. In-flight downloads check is_cancelled at
                                # their own top and return early.
                                for f in futures:
                                    f.cancel()
                                break
                            try:
                                future.result()
                            except Exception as exc:
                                # _download_one_track handles its own errors; this is
                                # only framework-level fallout (a worker crashed hard).
                                log.error("unexpected worker error", exc_info=exc)
                                self.error_signal.emit(f"Unexpected worker error: {exc}")
                finally:
                    # Reset only after executor shutdown: in-flight workers that
                    # observed False mid-run would emit single-track UI signals.
                    self._parallel_mode = False

            if self.is_cancelled():
                log.info("scrape cancelled by user (%d done before cancel)", self.counter)
                self.PlaylistCompleted.emit("Download cancelled")
                return

            # Report completion with failed track count
            ok = max(self._total_tracks - len(self._failed_tracks), 0)
            if self._failed_tracks:
                log.info("scrape done: %d ok, %d failed", ok, len(self._failed_tracks))
                log.info("failed tracks: %s", " | ".join(self._failed_tracks))
                self.PlaylistCompleted.emit(f"Done! {len(self._failed_tracks)} track(s) failed")
            else:
                log.info("scrape done: %d ok, 0 failed", self._total_tracks)
                self.PlaylistCompleted.emit("Download Complete!")

    def scrape_track(self, spotify_track_link, music_folder):
        """Download a single track from Spotify."""
        # Same reset as scrape_playlist — a reused scraper must not keep stale fails.
        with self._counter_lock:
            self.counter = 0
        with self._failed_lock:
            self._failed_tracks.clear()
        with self._filename_lock:
            self._in_flight_files.clear()
        self._parallel_mode = False
        self._total_tracks = 1

        url_type, track_id = detect_spotify_url_type(spotify_track_link)
        if url_type != "track":
            raise ValueError("Expected a track URL")

        try:
            spotify_api = self.ensure_spotifydown_api()
        except SpotifyDownAPIError as exc:
            raise RuntimeError(str(exc)) from exc

        track = spotify_api.get_track(track_id)
        log.info(
            "single-track scrape: %r by %r id=%s fmt=%s/%s",
            track.title,
            track.artists,
            track_id,
            self.audio_format,
            self.audio_quality,
        )
        self.song_Album.emit("Single Track Download")

        if not os.path.exists(music_folder):
            os.makedirs(music_folder)

        self.Resetprogress_signal.emit(0)

        track_title = track.title
        artists = track.artists
        sanitized_title = self.sanitize_text(track_title)
        sanitized_artists = self.sanitize_text(artists)
        filename = self._compose_filename(sanitized_title, sanitized_artists)
        filepath = os.path.join(music_folder, cap_filename(filename))

        album_name = track.album or ""
        release_date = track.release_date or ""
        cover_url = track.cover_url

        song_meta = {
            "title": track_title,
            "artists": artists,
            "album": album_name,
            "releaseDate": release_date,
            "cover": cover_url or "",
            "file": filepath,
            "trackNumber": 1,
            "wantLyrics": self.fetch_lyrics,
        }

        self.song_meta.emit(dict(song_meta))

        if os.path.exists(filepath):
            self.add_song_meta.emit(song_meta)
            self.increment_counter()
            self.PlaylistCompleted.emit("Track already exists!")
            return

        # Download via YouTube search
        search_query = f"ytsearch1:{track_title} {artists} audio"
        expected_dur = (track.duration_ms / 1000) if track.duration_ms else None
        try:
            final_path = self.download_track_audio(
                search_query,
                filepath,
                expected_duration_s=expected_dur,
                expected_title=track_title,
                expected_artists=artists,
            )
        except Exception as error_status:
            error_msg = self._get_user_friendly_error(error_status, track_title)
            log.error("single-track download failed: '%s'", track_title, exc_info=True)
            # record it: the CLI derives its failure count and exit code from
            # this list, and a silent single-track failure exited 0 with no file
            with self._failed_lock:
                self._failed_tracks.append(track_title)
            self.PlaylistCompleted.emit(error_msg)
            return

        if not final_path or not os.path.exists(final_path):
            log.warning("single-track produced no audio file: '%s'", track_title)
            with self._failed_lock:
                self._failed_tracks.append(track_title)
            self.PlaylistCompleted.emit("Download failed - no audio file produced")
            return

        song_meta["file"] = final_path
        self.add_song_meta.emit(song_meta)
        self.increment_counter()
        self.dlprogress_signal.emit(100)
        self.PlaylistCompleted.emit("Download Complete!")

    def increment_counter(self):
        with self._counter_lock:
            self.counter += 1
            current = self.counter
        self.count_updated.emit(current)  # Emit the signal with the updated count


# Scraper Thread
class ScraperThread(QThread):
    progress_update = pyqtSignal(str)

    def __init__(
        self,
        spotify_link,
        music_folder=None,
        cancel_event: threading.Event | None = None,
        **scraper_opts,
    ):
        super().__init__()
        self.spotify_link = spotify_link
        self.music_folder = music_folder or os.path.join(os.getcwd(), "music")
        self._cancel_event = cancel_event or threading.Event()
        # MusicScraper's explicit signature validates the option names
        self.scraper = MusicScraper(cancel_event=self._cancel_event, **scraper_opts)

    def request_cancel(self):
        """Request cancellation of the download."""
        self._cancel_event.set()

    def run(self):
        self.progress_update.emit("Scraping started...")
        try:
            # Detect URL type and handle accordingly
            url_type, _ = detect_spotify_url_type(self.spotify_link)
            if url_type == "track":
                self.scraper.scrape_track(self.spotify_link, self.music_folder)
            else:
                self.scraper.scrape_playlist(self.spotify_link, self.music_folder)
        except Exception as e:
            log.exception("scrape failed for %s", self.spotify_link)
            msg = str(e).strip() or "Download failed"
            # Ensure the UI marks this run failed (not "finished").
            with self.scraper._failed_lock:
                if not self.scraper._failed_tracks:
                    self.scraper._failed_tracks.append("(scrape failed)")
            self.scraper.error_signal.emit(msg)
            self.progress_update.emit(msg)


def _fetch_cover_bytes(url: str) -> bytes | None:
    """Download cover image bytes, returning None on any failure."""
    if not url:
        return None
    try:
        resp = requests.get(url, timeout=15)
        if resp.status_code == 200 and resp.content:
            return resp.content
    except (requests.RequestException, OSError) as exc:
        log.debug("cover fetch failed: %s", exc)
    return None


def _detect_image_mime(data: bytes) -> str:
    """Return the MIME string for image bytes, sniffed from magic numbers.

    Spotify currently serves JPEG covers; this function exists so a future
    switch to PNG (or a mid-flight content-type change) doesn't silently
    produce broken cover-art frames mis-tagged as JPEG.

    ref: JPEG magic ff d8 ff (any JFIF/Exif variant), per ISO/IEC 10918-1
    ref: PNG signature 89 50 4e 47 0d 0a 1a 0a, per W3C PNG spec section 5.2
    """
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    return "image/jpeg"  # safe default; Spotify has served JPEG since 2015


def _write_metadata_mp3(filename: str, tags: dict, cover_bytes: bytes | None) -> None:
    """Write ID3 tags + embedded cover art to an MP3.

    Tags and the APIC cover frame are written as ID3v2.3 with UTF-16 text
    encoding instead of mutagen's v2.4 / UTF-8 default. v2.3 + UTF-16 is the
    lowest common denominator that's understood by older iTunes, Windows
    Media Player, most car head-units, and stock Android players, none of
    which read v2.4 APIC frames reliably (closes #46).

    ref: ID3v2.3 spec section 3.3 (only encoding values $00 ISO-8859-1
         and $01 Unicode UTF-16+BOM are defined) https://id3.org/id3v2.3.0
    ref: ID3v2.4 spec adds $02 UTF-16BE and $03 UTF-8 (which is what
         mutagen writes by default) https://id3.org/id3v2.4.0-frames
    ref: mutagen `update_to_v23()` downgrades any UTF-8 frames to UTF-16
         before saving as v2.3 https://mutagen.readthedocs.io/en/latest/api/id3.html
    """
    audio = EasyID3(filename)
    audio["title"] = tags.get("title", "")
    audio["artist"] = tags.get("artists", "")
    audio["album"] = tags.get("album", "")
    audio["date"] = tags.get("releaseDate", "")
    track_num = tags.get("trackNumber") or 0
    if track_num:
        audio["tracknumber"] = str(track_num)
    # EasyID3.save() defaults to v2.4 + UTF-8. Passing v2_version=3 tells
    # mutagen to downgrade text frames to a v2.3-allowed encoding (UTF-16
    # with BOM for non-ASCII, Latin-1 for ASCII) before writing.
    audio.save(v2_version=3)
    lyrics = tags.get("lyrics")
    if cover_bytes or lyrics:
        id3 = ID3(filename)
        if cover_bytes:
            mime = _detect_image_mime(cover_bytes)
            # encoding=1 (UTF-16+BOM) is the only Unicode encoding v2.3 defines.
            # type=3 is "Cover (front)" per the v2.3 APIC enum.
            id3.add(APIC(encoding=1, mime=mime, type=3, desc="Cover", data=cover_bytes))
        if lyrics:
            # USLT is unique per (lang, desc); clear first so a re-tag replaces our text.
            # ref: ID3v2.3 section 4.9 https://id3.org/id3v2.3.0
            id3.delall("USLT")
            id3.add(USLT(encoding=1, lang="XXX", desc="", text=lyrics))
        id3.update_to_v23()
        id3.save(v2_version=3)


def _write_metadata_m4a(filename: str, tags: dict, cover_bytes: bytes | None) -> None:
    """Write iTunes atom tags + embedded cover art to an M4A/MP4.

    iTunes atoms (`covr`, `\xa9nam`, etc.) are a stable, version-less spec
    used by every MP4-aware player. The only knob worth getting right is
    the cover-art image format, which we sniff so a future PNG cover from
    Spotify doesn't get mis-tagged as JPEG.

    ref: mutagen MP4Tags atom keys (`\xa9nam`/`\xa9ART`/`\xa9alb`/`\xa9day`/
         `trkn`/`covr`) and MP4Cover.FORMAT_JPEG/PNG, which is the spec we
         write against https://mutagen.readthedocs.io/en/latest/api/mp4.html
    """
    from mutagen.mp4 import MP4, MP4Cover

    audio = MP4(filename)
    audio["\xa9nam"] = tags.get("title", "")
    audio["\xa9ART"] = tags.get("artists", "")
    audio["\xa9alb"] = tags.get("album", "")
    date = tags.get("releaseDate", "")
    if date:
        audio["\xa9day"] = date
    track_num = tags.get("trackNumber") or 0
    if track_num:
        audio["trkn"] = [(int(track_num), 0)]
    if cover_bytes:
        mime = _detect_image_mime(cover_bytes)
        fmt = MP4Cover.FORMAT_PNG if mime == "image/png" else MP4Cover.FORMAT_JPEG
        audio["covr"] = [MP4Cover(cover_bytes, imageformat=fmt)]
    if tags.get("lyrics"):
        audio["\xa9lyr"] = tags["lyrics"]
    audio.save()


def _write_metadata_flac(filename: str, tags: dict, cover_bytes: bytes | None) -> None:
    """Write Vorbis comments + embedded cover art to a FLAC.

    FLAC's Picture block carries an explicit MIME string, so we sniff the
    image type and pass it through. Vorbis comments are always UTF-8 and
    universally supported, so nothing else is version-sensitive here.

    ref: FLAC METADATA_BLOCK_PICTURE format spec
         https://xiph.org/flac/format.html#metadata_block_picture
    """
    from mutagen.flac import FLAC, Picture

    audio = FLAC(filename)
    audio["title"] = tags.get("title", "")
    audio["artist"] = tags.get("artists", "")
    audio["album"] = tags.get("album", "")
    date = tags.get("releaseDate", "")
    if date:
        audio["date"] = date
    track_num = tags.get("trackNumber") or 0
    if track_num:
        audio["tracknumber"] = str(track_num)
    if cover_bytes:
        # add_picture() appends; clear first so a re-tag doesn't stack duplicate covers
        audio.clear_pictures()
        pic = Picture()
        pic.type = 3  # Front cover
        pic.mime = _detect_image_mime(cover_bytes)
        pic.desc = "Cover"
        pic.data = cover_bytes
        audio.add_picture(pic)
    if tags.get("lyrics"):
        audio["lyrics"] = tags["lyrics"]
    audio.save()


def _write_metadata_opus(filename: str, tags: dict, cover_bytes: bytes | None) -> None:
    """Write Vorbis comments + embedded cover art to an Ogg Opus file.

    Ogg has no picture block of its own: the cover is a base64 FLAC picture
    block inside a METADATA_BLOCK_PICTURE comment.

    ref: https://wiki.xiph.org/VorbisComment#METADATA_BLOCK_PICTURE
    ref: opus comment header, RFC 7845 section 5.2
    """
    import base64

    from mutagen.flac import Picture
    from mutagen.oggopus import OggOpus

    audio = OggOpus(filename)
    audio["title"] = tags.get("title", "")
    audio["artist"] = tags.get("artists", "")
    audio["album"] = tags.get("album", "")
    date = tags.get("releaseDate", "")
    if date:
        audio["date"] = date
    track_num = tags.get("trackNumber") or 0
    if track_num:
        audio["tracknumber"] = str(track_num)
    if cover_bytes:
        pic = Picture()
        pic.type = 3  # Front cover
        pic.mime = _detect_image_mime(cover_bytes)
        pic.desc = "Cover"
        pic.data = cover_bytes
        audio["metadata_block_picture"] = [base64.b64encode(pic.write()).decode("ascii")]
    if tags.get("lyrics"):
        audio["lyrics"] = tags["lyrics"]
    audio.save()


def _write_metadata_wav(filename: str, tags: dict, cover_bytes: bytes | None) -> None:
    """Write ID3v2.3 tags + cover art into a WAV file's "id3 " chunk.

    RIFF readers skip chunks they don't know, so the audio plays everywhere;
    players that read tags from wav at all read this chunk. v2.3 and UTF-16
    for the same reason as mp3.

    ref: https://mutagen.readthedocs.io/en/latest/api/wave.html
    """
    from mutagen.id3 import TALB, TDRC, TIT2, TPE1, TRCK
    from mutagen.wave import WAVE

    audio = WAVE(filename)
    if audio.tags is None:
        audio.add_tags()
    id3 = audio.tags
    id3.setall("TIT2", [TIT2(encoding=1, text=tags.get("title", ""))])
    id3.setall("TPE1", [TPE1(encoding=1, text=tags.get("artists", ""))])
    id3.setall("TALB", [TALB(encoding=1, text=tags.get("album", ""))])
    if tags.get("releaseDate"):
        id3.setall("TDRC", [TDRC(encoding=1, text=tags["releaseDate"])])
    track_num = tags.get("trackNumber") or 0
    if track_num:
        id3.setall("TRCK", [TRCK(encoding=1, text=str(track_num))])
    if cover_bytes:
        mime = _detect_image_mime(cover_bytes)
        id3.setall("APIC", [APIC(encoding=1, mime=mime, type=3, desc="Cover", data=cover_bytes)])
    if tags.get("lyrics"):
        id3.setall("USLT", [USLT(encoding=1, lang="XXX", desc="", text=tags["lyrics"])])
    id3.update_to_v23()
    audio.save(v2_version=3)


_METADATA_WRITERS = {
    ".mp3": _write_metadata_mp3,
    ".m4a": _write_metadata_m4a,
    ".flac": _write_metadata_flac,
    ".opus": _write_metadata_opus,
    ".wav": _write_metadata_wav,
}


class WritingMetaTagsThread(QThread):
    tags_success = pyqtSignal(str)

    def __init__(self, tags, filename):
        super().__init__()
        self.tags = tags
        self.filename = filename

    def run(self):
        """Write tags + cover art synchronously, dispatching on file extension.

        Each container uses a different tag system: ID3 for mp3 and wav,
        iTunes atoms for m4a, Vorbis comments for flac and opus.
        """
        try:
            log.info("writing tags: %s", self.filename)
            ext = os.path.splitext(self.filename)[1].lower()
            writer = _METADATA_WRITERS.get(ext)
            if writer is None:
                self.tags_success.emit("Tags skipped (unsupported container)")
                return

            cover_bytes = _fetch_cover_bytes(self.tags.get("cover", ""))
            tags = dict(self.tags)
            if tags.get("wantLyrics"):
                # opt-in lookup; None (not found / offline) just leaves the file without lyrics
                tags["lyrics"] = fetch_lyrics(
                    tags.get("title", ""), tags.get("artists", ""), app_version=__version__
                )
                log.info("lyrics %s: %s", "found" if tags["lyrics"] else "not found", self.filename)
            writer(self.filename, tags, cover_bytes)
            self.tags_success.emit("Tags added successfully")
        except Exception:
            log.error("tag write failed: %s", self.filename, exc_info=True)


class DownloadThumbnail(QThread):
    """Fetch and decode one cover off the main thread; the url rides along so the
    panel can drop art for a track it has already moved on from."""

    thumbnail_ready = pyqtSignal(str, object)  # url, QImage

    def __init__(self, url):
        super().__init__()
        self.url = url

    def run(self):
        if not self.url:
            return
        # Prefer Spotify's 300px asset when the desktop client hands us the 640px id
        url = self.url
        if "ab67616d0000b273" in url:
            url = url.replace("ab67616d0000b273", "ab67616d00001e02")
        try:
            response = requests.get(url, timeout=4)
            if response.status_code == 200:
                image = QImage()
                if image.loadFromData(response.content):
                    # Emit with the original url so show_cover matching still works
                    self.thumbnail_ready.emit(self.url, image)
        except Exception as exc:
            log.debug("thumbnail fetch failed: %s", exc)


class SettingsDialog(QDialog):
    """Organized Shazify settings: Interface, Downloads, Files, Matching, YouTube."""

    def __init__(self, parent, config: dict):
        super().__init__(parent)
        self.setWindowTitle("Shazify Settings")
        self.setModal(True)
        self.setMinimumWidth(560)
        self._config = dict(config)

        from PyQt6.QtGui import QFontMetrics, QPalette
        from PyQt6.QtWidgets import QFrame, QLabel, QLineEdit, QScrollArea, QSizePolicy, QStyle, QWidget

        try:
            from shazify_ui import LucideIconButton
        except ImportError:
            LucideIconButton = None  # type: ignore

        # --- controls ---
        self._show_preview_cb = QCheckBox("Show preview panel")
        self._show_preview_cb.setChecked(bool(self._config.get("show_preview", True)))
        self._auto_download_cb = QCheckBox("Auto-download playing tracks")
        self._auto_download_cb.setChecked(bool(self._config.get("auto_download", False)))
        self._add_meta_tags_cb = QCheckBox("Write tags & cover art")
        self._add_meta_tags_cb.setChecked(bool(self._config.get("add_meta_tags", True)))

        self._folder_label = QLineEdit(self._config.get("download_path") or "(not set)")
        self._folder_label.setReadOnly(True)
        self._folder_label.setFrame(False)
        self._folder_label.setCursorPosition(0)
        self._folder_label.setToolTip(self._folder_label.text())
        self._folder_label.setStyleSheet("QLineEdit { background: transparent; padding: 0; }")
        browse = QPushButton("Choose folder")
        browse.clicked.connect(self._choose_folder)
        folder_row = QHBoxLayout()
        folder_row.addWidget(self._folder_label, 1)
        folder_row.addWidget(browse)

        self._format_cb = QComboBox()
        for key in SUPPORTED_FORMATS:
            self._format_cb.addItem(key)
        self._format_cb.setCurrentText(self._config.get("format", "mp3"))
        self._format_cb.currentTextChanged.connect(self._on_format_change)

        self._quality_cb = QComboBox()
        for q in SUPPORTED_QUALITIES:
            self._quality_cb.addItem(f"{q} kbps")
        current_q = self._config.get("quality", "192")
        self._quality_cb.setCurrentText(f"{current_q} kbps")

        self._include_track_number_cb = QCheckBox()
        self._include_track_number_cb.setChecked(self._config.get("include_track_number", False))

        self._filename_style_cb = QComboBox()
        self._filename_style_cb.addItems(["Song - Artist", "Artist - Song", "Song only"])
        if self._config.get("title_only", False):
            self._filename_style_cb.setCurrentText("Song only")
        elif self._config.get("artist_first", False):
            self._filename_style_cb.setCurrentText("Artist - Song")

        self._filename_preview = QLabel()
        self._filename_preview.setStyleSheet("font-weight: 600;")
        self._include_track_number_cb.toggled.connect(self._update_filename_preview)
        self._filename_style_cb.currentTextChanged.connect(self._update_filename_preview)

        self._sample_rate_labels = {
            "auto": "auto (keep source)",
            "44100": "44.1 kHz",
            "48000": "48 kHz",
        }
        self._sample_rate_cb = QComboBox()
        for value in SUPPORTED_SAMPLE_RATES:
            self._sample_rate_cb.addItem(self._sample_rate_labels[value])
        current_sr = self._config.get("sample_rate", "auto")
        if current_sr not in SUPPORTED_SAMPLE_RATES:
            current_sr = "auto"
        self._sample_rate_cb.setCurrentText(self._sample_rate_labels[current_sr])

        self._loose_match_cb = QCheckBox()
        self._loose_match_cb.setChecked(self._config.get("loose_match", False))

        self._lyrics_cb = QCheckBox()
        self._lyrics_cb.setChecked(self._config.get("lyrics", False))

        self._cookie_source_cb = QComboBox()
        self._cookie_source_cb.addItem("Off (default)", "off")
        self._cookie_source_cb.addItem("From browser", "browser")
        self._cookie_source_cb.addItem("From cookies.txt file", "file")

        self._cookie_browser_cb = QComboBox()
        for key, label in cookie_browsers_for_platform():
            self._cookie_browser_cb.addItem(label, key)

        self._cookie_file_label = QLineEdit(self._config.get("cookies_file") or "(not set)")
        self._cookie_file_label.setReadOnly(True)
        self._cookie_file_label.setFrame(False)
        self._cookie_file_label.setCursorPosition(0)
        self._cookie_file_label.setToolTip(self._cookie_file_label.text())
        self._cookie_file_label.setStyleSheet("QLineEdit { background: transparent; padding: 0; }")
        cookie_browse = QPushButton("Choose file")
        cookie_browse.clicked.connect(self._choose_cookies_file)
        self._cookie_file_row = QHBoxLayout()
        self._cookie_file_row.addWidget(self._cookie_file_label, 1)
        self._cookie_file_row.addWidget(cookie_browse)

        saved_browser = (self._config.get("cookies_from_browser") or "").strip().lower()
        saved_file = (self._config.get("cookies_file") or "").strip()
        if saved_browser:
            self._cookie_source_cb.setCurrentIndex(
                self._cookie_source_cb.findData("browser")
            )
            idx = self._cookie_browser_cb.findData(saved_browser)
            if idx >= 0:
                self._cookie_browser_cb.setCurrentIndex(idx)
        elif saved_file:
            self._cookie_source_cb.setCurrentIndex(self._cookie_source_cb.findData("file"))
            self._cookie_file_label.setText(saved_file)
            self._cookie_file_label.setCursorPosition(0)
            self._cookie_file_label.setToolTip(saved_file)
        self._cookie_source_cb.currentIndexChanged.connect(self._sync_cookie_controls)
        self._sync_cookie_controls()

        self._ui_scale_labels = {value: f"{value}%" for value in SUPPORTED_UI_SCALES}
        self._ui_scale_cb = QComboBox()
        for value in SUPPORTED_UI_SCALES:
            self._ui_scale_cb.addItem(self._ui_scale_labels[value])
        current_scale = self._config.get("ui_scale", "100")
        if current_scale not in SUPPORTED_UI_SCALES:
            current_scale = "100"
        self._ui_scale_cb.setCurrentText(self._ui_scale_labels[current_scale])
        self._disable_scales_larger_than_screen()

        self._on_format_change(self._format_cb.currentText())
        self._update_filename_preview()

        sections = [
            (
                "eye",
                "Interface",
                [
                    (
                        "Preview:",
                        self._show_preview_cb,
                        "Side panel shows the Spotify track that is playing, with add / download / copy.",
                    ),
                    (
                        "Auto-download:",
                        self._auto_download_cb,
                        "When Spotify moves to the next song, Shazify queues and downloads it. "
                        "Failures retry automatically (same as the preview Auto button).",
                    ),
                    (
                        "Tags:",
                        self._add_meta_tags_cb,
                        "Embed title, artist, album and cover art into downloaded files.",
                    ),
                    (
                        "Window size:",
                        self._ui_scale_cb,
                        "Scales the whole window. Sizes that would not fit this screen are greyed out. "
                        "Takes effect when Shazify next opens.",
                    ),
                ],
            ),
            (
                "folder",
                "Downloads",
                [
                    (
                        "Download folder:",
                        folder_row,
                        "Each playlist or album becomes its own folder inside this directory.",
                    ),
                    (
                        "Audio format:",
                        self._format_cb,
                        "mp3 plays everywhere. m4a is smaller. flac and wav keep the source audio.",
                    ),
                    (
                        "Audio quality:",
                        self._quality_cb,
                        "Applies to mp3, m4a and opus. YouTube source is ~128 kbps.",
                    ),
                    (
                        "Sample rate:",
                        self._sample_rate_cb,
                        "auto keeps the source rate. Applies to mp3, flac and wav.",
                    ),
                ],
            ),
            (
                "list",
                "Files",
                [
                    (
                        "Track number:",
                        self._include_track_number_cb,
                        'Off → "Song - Artist.mp3". On → "01. Song - Artist.mp3".',
                    ),
                    (
                        "Filename style:",
                        self._filename_style_cb,
                        '"Song only" keeps the artist out of the filename; tags still include artist.',
                    ),
                    ("Filename preview:", self._filename_preview, ""),
                ],
            ),
            (
                "search",
                "Matching",
                [
                    (
                        "Closest match:",
                        self._loose_match_cb,
                        "Off skips rather than risk wrong audio. On recovers cross-script titles.",
                    ),
                    (
                        "Embed lyrics:",
                        self._lyrics_cb,
                        "Looks up lyrics on lrclib.net. Needs Tags to be on.",
                    ),
                ],
            ),
            (
                "link",
                "YouTube",
                [
                    (
                        "Cookies:",
                        self._cookie_source_cb,
                        "Leave Off unless YouTube refuses downloads with a bot check. "
                        "Browser cookies stay fresher than an exported file.",
                    ),
                    (
                        "Browser:",
                        self._cookie_browser_cb,
                        "Must be signed into youtube.com. Close the browser if reading fails.",
                    ),
                    (
                        "Cookies file:",
                        self._cookie_file_row,
                        "Netscape cookies.txt with youtube.com cookies.",
                    ),
                ],
            ),
        ]

        label_texts = [lbl for _, _, rows in sections for lbl, _, _ in rows]
        _fm = QFontMetrics(self.font())
        LABEL_W = max(_fm.horizontalAdvance(lbl) for lbl in label_texts) + 8
        _fg = self.palette().color(QPalette.ColorRole.WindowText)
        _hint_color = f"rgba({_fg.red()}, {_fg.green()}, {_fg.blue()}, 160)"
        _muted = f"rgba({_fg.red()}, {_fg.green()}, {_fg.blue()}, 200)"

        def _setting_block(label_text: str, control, hint_text: str) -> QFrame:
            container = QFrame()
            box = QVBoxLayout(container)
            box.setSpacing(4)
            box.setContentsMargins(0, 0, 0, 10)
            row = QHBoxLayout()
            row.setSpacing(10)
            row.setContentsMargins(0, 0, 0, 0)
            name = QLabel(label_text)
            name.setMinimumWidth(LABEL_W)
            name.setMaximumWidth(LABEL_W)
            name.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            row.addWidget(name)
            if isinstance(control, QHBoxLayout):
                row.addLayout(control, 1)
            else:
                row.addWidget(control, 1)
            box.addLayout(row)
            if hint_text:
                hint = QLabel(hint_text)
                hint.setWordWrap(True)
                hint.setStyleSheet(f"color: {_hint_color}; font-size: 11px;")
                hint.setContentsMargins(LABEL_W + 12, 2, 4, 0)
                hint.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
                box.addWidget(hint)
            return container

        def _section_header(icon_kind: str, title: str) -> QWidget:
            wrap = QWidget()
            row = QHBoxLayout(wrap)
            row.setContentsMargins(0, 14, 0, 8)
            row.setSpacing(8)
            if LucideIconButton is not None:
                icon = LucideIconButton(icon_kind, size=24, icon=14)
                icon.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
                icon.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                row.addWidget(icon, 0, Qt.AlignmentFlag.AlignVCenter)
            label = QLabel(title)
            label.setStyleSheet(
                f"font-size: 13px; font-weight: 700; letter-spacing: 0.3px; color: {_muted};"
            )
            row.addWidget(label, 0, Qt.AlignmentFlag.AlignVCenter)
            row.addStretch(1)
            return wrap

        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        open_logs = btns.addButton("Open logs folder", QDialogButtonBox.ButtonRole.ActionRole)
        open_logs.setToolTip(log_file_path())
        open_logs.clicked.connect(self._open_logs)

        rows_host = QWidget()
        rows = QVBoxLayout(rows_host)
        rows.setSpacing(0)
        rows.setContentsMargins(4, 0, 4, 0)
        for icon_kind, title, items in sections:
            rows.addWidget(_section_header(icon_kind, title))
            for label, control, hint in items:
                rows.addWidget(_setting_block(label, control, hint))
        rows.addStretch(1)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setWidget(rows_host)

        layout = QVBoxLayout(self)
        layout.addWidget(self._scroll, 1)
        layout.addWidget(btns)

        rows.activate()
        screen = self.screen() or QApplication.primaryScreen()
        avail = screen.availableGeometry() if screen is not None else None
        content_w = max(rows_host.sizeHint().width() + 40, 620)
        if avail is not None:
            content_w = min(content_w, int(avail.width() * 0.9))
        layout.activate()
        edge = layout.contentsMargins()
        bar = self._scroll.verticalScrollBar()
        style = self._scroll.style()
        floats = style.styleHint(QStyle.StyleHint.SH_ScrollBar_Transient, None, bar)
        bar_w = 0 if floats else style.pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent, None, bar)
        rows_w = content_w - edge.left() - edge.right() - bar_w
        around = layout.totalSizeHint().height() - self._scroll.sizeHint().height()
        content_h = rows.totalHeightForWidth(rows_w) + around + 2
        if avail is not None:
            content_h = min(content_h, int(avail.height() * 0.9))
        self.resize(content_w, content_h)

    def _open_logs(self):
        """Reveal the log folder in the OS file manager."""
        from PyQt6.QtCore import QUrl
        from PyQt6.QtGui import QDesktopServices

        log_dir = _log_dir()
        with contextlib.suppress(OSError):
            os.makedirs(log_dir, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(log_dir))

    def _choose_folder(self):
        start = (
            self._folder_label.text()
            if os.path.isdir(self._folder_label.text())
            else os.path.expanduser("~")
        )
        folder = QFileDialog.getExistingDirectory(
            self,
            "Select Download Folder",
            start,
            QFileDialog.Option.ShowDirsOnly | QFileDialog.Option.DontResolveSymlinks,
        )
        if folder:
            # Only append "Shazify" when the user picked a non-Shazify folder,
            # otherwise re-selecting the existing destination creates nested
            # Shazify/Shazify/... paths.
            chosen = (
                folder
                if os.path.basename(folder.rstrip(os.sep)) == "Shazify"
                else os.path.join(folder, "Shazify")
            )
            self._folder_label.setText(chosen)
            self._folder_label.setCursorPosition(0)
            self._folder_label.setToolTip(chosen)

    def _sync_cookie_controls(self) -> None:
        source = self._cookie_source_cb.currentData()
        self._cookie_browser_cb.setEnabled(source == "browser")
        file_on = source == "file"
        self._cookie_file_label.setEnabled(file_on)
        for i in range(self._cookie_file_row.count()):
            item = self._cookie_file_row.itemAt(i)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.setEnabled(file_on)

    def _choose_cookies_file(self):
        start = self._cookie_file_label.text()
        if not os.path.isfile(start):
            start = os.path.expanduser("~")
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select YouTube cookies.txt",
            start,
            "Cookie files (*.txt);;All files (*)",
        )
        if path:
            self._cookie_file_label.setText(path)
            self._cookie_file_label.setCursorPosition(0)
            self._cookie_file_label.setToolTip(path)

    def _on_format_change(self, fmt: str) -> None:
        """Lossless formats (flac/wav) ignore the bitrate selector. The
        sample-rate selector only applies to formats that always transcode
        (mp3/flac/wav): opus is 48 kHz-only and m4a may stream-copy."""
        is_lossy = SUPPORTED_FORMATS.get(fmt, {}).get("lossy", True)
        self._quality_cb.setEnabled(is_lossy)
        self._sample_rate_cb.setEnabled(fmt in ("mp3", "flac", "wav"))

    def _disable_scales_larger_than_screen(self) -> None:
        """Grey out sizes at which the window would not fit this screen.

        The window is WINDOW_W x WINDOW_H at the factor in effect now, so a
        candidate size changes it in proportion to that factor."""
        screen = self.screen() or QApplication.primaryScreen()
        if screen is None:
            return
        avail = screen.availableGeometry()
        current = _current_ui_factor()
        model = self._ui_scale_cb.model()
        for i, value in enumerate(SUPPORTED_UI_SCALES):
            factor = int(value) / 100 / current
            fits = WINDOW_W * factor <= avail.width() and WINDOW_H * factor <= avail.height()
            model.item(i).setEnabled(fits)

    def _update_filename_preview(self) -> None:
        style = self._filename_style_cb.currentText()
        stem = "Song" if style == "Song only" else style
        prefix = "01. " if self._include_track_number_cb.isChecked() else ""
        self._filename_preview.setText(f"{prefix}{stem}.mp3")

    def result_config(self) -> dict:
        self._config["download_path"] = self._folder_label.text()
        self._config["format"] = self._format_cb.currentText()
        self._config["quality"] = self._quality_cb.currentText().split()[0]
        self._config["include_track_number"] = self._include_track_number_cb.isChecked()
        style = self._filename_style_cb.currentText()
        self._config["title_only"] = style == "Song only"
        if style == "Song only":
            # keep the stored order preference so switching back remembers it
            self._config.setdefault("artist_first", False)
        else:
            self._config["artist_first"] = style == "Artist - Song"
        label_to_value = {v: k for k, v in self._sample_rate_labels.items()}
        self._config["sample_rate"] = label_to_value.get(self._sample_rate_cb.currentText(), "auto")
        self._config["loose_match"] = self._loose_match_cb.isChecked()
        self._config["lyrics"] = self._lyrics_cb.isChecked()
        self._config["show_preview"] = self._show_preview_cb.isChecked()
        self._config["auto_download"] = self._auto_download_cb.isChecked()
        self._config["add_meta_tags"] = self._add_meta_tags_cb.isChecked()
        scale_label_to_value = {v: k for k, v in self._ui_scale_labels.items()}
        self._config["ui_scale"] = scale_label_to_value.get(self._ui_scale_cb.currentText(), "100")
        source = self._cookie_source_cb.currentData()
        if source == "browser":
            self._config["cookies_from_browser"] = self._cookie_browser_cb.currentData()
            # browser cookies win; clear a leftover export path so preflight stays simple
            self._config["cookies_file"] = None
        elif source == "file":
            path = self._cookie_file_label.text().strip()
            self._config["cookies_file"] = (
                path if path and path != "(not set)" else None
            )
            self._config["cookies_from_browser"] = None
        else:
            self._config["cookies_file"] = None
            self._config["cookies_from_browser"] = None
        return self._config


class UpdateNotifier(QDialog):
    """Toast-style 'new version available' card. Static copy, dynamic versions,
    so there's no per-release content to maintain. Download opens the releases
    page (where the auto-generated changelog already lives)."""

    def __init__(self, parent, current: str, latest: str, url: str):
        super().__init__(parent)
        from PyQt6.QtGui import QColor, QFont, QFontMetrics
        from PyQt6.QtWidgets import QFrame, QLabel, QWidget

        self._url = url
        self.setWindowTitle("Update available")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setModal(True)
        self.setFont(QFont("Arial", 10))

        ink, mute = "#F5F5F5", "rgba(255,255,255,0.45)"
        black_a, black_b = "#1C1C1C", "#000000"

        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 26, 28, 30)  # room for the drop shadow
        # fractional dpi under-measures the wrapped body and squeezes the card (#64)
        outer.setSizeConstraint(QVBoxLayout.SizeConstraint.SetFixedSize)

        card = QFrame()
        card.setObjectName("card")
        card.setFixedWidth(430)
        card.setStyleSheet(
            "QFrame#card{"
            f"background:qlineargradient(spread:pad, x1:0, y1:0, x2:0.35, y2:1,"
            f"stop:0 {black_a}, stop:0.42 #0C0C0C, stop:1 {black_b});"
            "border:1px solid rgba(255,255,255,0.08);border-radius:18px;}"
        )
        shadow = QGraphicsDropShadowEffect(blurRadius=48, xOffset=0, yOffset=16)
        shadow.setColor(QColor(0, 0, 0, 160))
        card.setGraphicsEffect(shadow)
        outer.addWidget(card)

        v = QVBoxLayout(card)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        header = QFrame()
        header.setObjectName("hdr")
        header.setStyleSheet(
            "QFrame#hdr{border-top-left-radius:18px;border-top-right-radius:18px;"
            "background:transparent;}"
        )
        hv = QVBoxLayout(header)
        hv.setContentsMargins(26, 20, 26, 22)
        hv.setSpacing(0)  # gaps are set explicitly between rows below

        eyebrow = QLabel("UPDATE AVAILABLE")
        ef = QFont("Arial", 9, QFont.Weight.Bold)
        ef.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.5)
        eyebrow.setFont(ef)
        eyebrow.setStyleSheet("color: rgba(255,255,255,0.55);")
        hv.addWidget(eyebrow)
        hv.addSpacing(8)

        name = QLabel("Shazify")
        nfont = QFont("Arial", 22, QFont.Weight.Bold)
        name.setFont(nfont)
        name.setStyleSheet("color: #FFFFFF;")
        # large bold glyphs exceed QLabel's tight default box; reserve full height
        name.setMinimumHeight(QFontMetrics(nfont).height() + 10)
        hv.addWidget(name)
        hv.addSpacing(10)  # clear gap so the 'y' descender never crowds the version line

        # current -> new, read left to right; new version brighter/bold to draw the eye
        prog = QLabel(
            f'<span style="color:rgba(255,255,255,0.55)">{current}</span>'
            "&nbsp;&nbsp;&#8594;&nbsp;&nbsp;"
            f'<span style="color:#FFFFFF;font-weight:bold">{latest}</span>'
        )
        pfont = QFont("Arial", 13)
        prog.setFont(pfont)
        prog.setMinimumHeight(QFontMetrics(pfont).height() + 6)
        hv.addWidget(prog)
        v.addWidget(header)

        body = QWidget()
        bv = QVBoxLayout(body)
        bv.setContentsMargins(26, 22, 26, 6)
        msg = QLabel(
            "A newer version of Shazify is available. Download it from the "
            "releases page to get the latest fixes and improvements."
        )
        msg.setWordWrap(True)
        msg.setFont(QFont("Arial", 10))
        msg.setStyleSheet(f"color: {mute};")
        bv.addWidget(msg)
        v.addWidget(body)

        footer = QWidget()
        fv = QHBoxLayout(footer)
        fv.setContentsMargins(26, 8, 26, 22)
        fv.setSpacing(10)

        later = QPushButton("Remind me later")
        later.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        later.setFont(QFont("Arial", 10, QFont.Weight.Bold))
        later.setFixedHeight(40)
        later.setStyleSheet(
            f"QPushButton{{background:transparent;color:{mute};border:none;}}"
            f"QPushButton:hover{{color:{ink};}}"
        )
        later.clicked.connect(self.reject)
        fv.addWidget(later)
        fv.addStretch(1)

        download = QPushButton("Download")
        download.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        download.setFont(QFont("Arial", 10, QFont.Weight.Bold))
        download.setFixedSize(132, 40)
        download.setStyleSheet(
            "QPushButton{background:#FFFFFF;color:#0A0A0A;border-radius:10px;}"
            "QPushButton:hover{background:#F2F2F2;}"
        )
        download.clicked.connect(self._open_releases)
        fv.addWidget(download)
        v.addWidget(footer)

    def _open_releases(self):
        from PyQt6.QtCore import QUrl
        from PyQt6.QtGui import QDesktopServices

        if not QDesktopServices.openUrl(QUrl(self._url)):
            log.warning("could not open releases page in browser: %s", self._url)
        self.accept()


class StarPromptNotifier(QDialog):
    """One-time 'star the repo' card, shown the moment the first song of the
    user's first download lands on disk (owner call: value is proven by a
    real file and the user is mid-wait; huge playlists never reach
    'complete' in one sitting, so completion was the wrong hook). Same card
    pattern as UpdateNotifier so it inherits the high-dpi behaviour verified
    for 2.0.13. Shown exactly once per install: the config flag is persisted
    before the dialog opens, so even a crash mid-dialog can never make it
    nag twice."""

    def __init__(self, parent):
        super().__init__(parent)
        from PyQt6.QtGui import QColor, QFont, QFontMetrics
        from PyQt6.QtWidgets import QFrame, QLabel, QWidget

        self._url = AUTHOR_URL
        self.setWindowTitle("Enjoying Shazify?")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setModal(True)
        self.setFont(QFont("Arial", 10))

        ink, mute = "#F5F5F5", "rgba(255,255,255,0.45)"
        black_a, black_b = "#1C1C1C", "#000000"

        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 26, 28, 30)  # room for the drop shadow
        # fractional dpi under-measures the wrapped body and squeezes the card (#64)
        outer.setSizeConstraint(QVBoxLayout.SizeConstraint.SetFixedSize)

        card = QFrame()
        card.setObjectName("card")
        card.setFixedWidth(430)
        card.setStyleSheet(
            "QFrame#card{"
            f"background:qlineargradient(spread:pad, x1:0, y1:0, x2:0.35, y2:1,"
            f"stop:0 {black_a}, stop:0.42 #0C0C0C, stop:1 {black_b});"
            "border:1px solid rgba(255,255,255,0.08);border-radius:18px;}"
        )
        shadow = QGraphicsDropShadowEffect(blurRadius=48, xOffset=0, yOffset=16)
        shadow.setColor(QColor(0, 0, 0, 160))
        card.setGraphicsEffect(shadow)
        outer.addWidget(card)

        v = QVBoxLayout(card)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        header = QFrame()
        header.setObjectName("hdr")
        header.setStyleSheet(
            "QFrame#hdr{border-top-left-radius:18px;border-top-right-radius:18px;"
            "background:transparent;}"
        )
        hv = QVBoxLayout(header)
        hv.setContentsMargins(26, 20, 26, 22)
        hv.setSpacing(0)  # gaps are set explicitly between rows below

        eyebrow = QLabel("FIRST SONG DOWNLOADED")
        ef = QFont("Arial", 9, QFont.Weight.Bold)
        ef.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.5)
        eyebrow.setFont(ef)
        eyebrow.setStyleSheet("color: rgba(255,255,255,0.55);")
        hv.addWidget(eyebrow)
        hv.addSpacing(8)

        name = QLabel("Enjoying Shazify?")
        nfont = QFont("Arial", 22, QFont.Weight.Bold)
        name.setFont(nfont)
        name.setStyleSheet("color: #FFFFFF;")
        # large bold glyphs exceed QLabel's tight default box; reserve full height
        name.setMinimumHeight(QFontMetrics(nfont).height() + 10)
        hv.addWidget(name)
        hv.addSpacing(6)  # descender room; 'j'/'y'/'g' tails clip at 1.5x without it
        v.addWidget(header)

        body = QWidget()
        bv = QVBoxLayout(body)
        bv.setContentsMargins(26, 22, 26, 6)
        msg = QLabel(
            "A star on GitHub keeps this project alive - it's how new people "
            "find Shazify, and it takes five seconds. This asks once and never "
            "again."
        )
        msg.setWordWrap(True)
        msg.setFont(QFont("Arial", 10))
        msg.setStyleSheet(f"color: {mute};")
        bv.addWidget(msg)
        v.addWidget(body)

        footer = QWidget()
        fv = QHBoxLayout(footer)
        fv.setContentsMargins(26, 8, 26, 22)
        fv.setSpacing(10)

        later = QPushButton("Maybe later")
        later.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        later.setFont(QFont("Arial", 10, QFont.Weight.Bold))
        later.setFixedHeight(40)
        # pad right so the invisible hit area matches the other card's dismiss
        later.setStyleSheet(
            f"QPushButton{{background:transparent;color:{mute};border:none;"
            "text-align:left;padding-right:32px;}"
            f"QPushButton:hover{{color:{ink};}}"
        )
        later.clicked.connect(self.reject)
        fv.addWidget(later)
        fv.addStretch(1)

        star = QPushButton("Star on GitHub")
        star.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        sfont = QFont("Arial", 10, QFont.Weight.Bold)
        star.setFont(sfont)
        star.setFixedHeight(40)
        # metrics-derived width; a fixed box clips when linux substitutes arial
        star.setMinimumWidth(QFontMetrics(sfont).horizontalAdvance("Star on GitHub") + 44)
        star.setStyleSheet(
            "QPushButton{background:#FFFFFF;color:#0A0A0A;border-radius:10px;"
            "padding-left:18px;padding-right:18px;}"
            "QPushButton:hover{background:#F2F2F2;}"
        )
        star.clicked.connect(self._open_repo)
        fv.addWidget(star)
        v.addWidget(footer)

    def _open_repo(self):
        from PyQt6.QtCore import QUrl
        from PyQt6.QtGui import QDesktopServices

        if not QDesktopServices.openUrl(QUrl(self._url)):
            log.warning("could not open repo page in browser: %s", self._url)
        self.accept()


class PermissionsSetupDialog(QDialog):
    """First-run permissions walkthrough so Automation / Accessibility / FFmpeg don't bite later."""

    def __init__(self, parent=None):
        super().__init__(parent)
        from PyQt6.QtGui import QFont
        from PyQt6.QtWidgets import QFrame, QLabel, QWidget

        self.setWindowTitle(f"{APP_NAME} setup")
        self.setModal(True)
        self.setMinimumWidth(460)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 20, 22, 22)

        card = QFrame()
        card.setObjectName("setupCard")
        card.setStyleSheet(
            "QFrame#setupCard{"
            "background:qlineargradient(spread:pad, x1:0, y1:0, x2:0.35, y2:1,"
            "stop:0 #1C1C1C, stop:0.42 #0C0C0C, stop:1 #000000);"
            "border:1px solid rgba(255,255,255,0.08);border-radius:18px;}"
            "QLabel{color:#FFFFFF;background:transparent;}"
            "QPushButton{border:none;border-radius:12px;font-weight:650;padding:10px 14px;}"
            "QPushButton#primary{background:#FFFFFF;color:#0A0A0A;}"
            "QPushButton#primary:hover{background:#F2F2F2;}"
            "QPushButton#ghost{background:rgba(255,255,255,0.06);color:rgba(255,255,255,0.85);}"
            "QPushButton#ghost:hover{background:rgba(255,255,255,0.12);}"
        )
        outer.addWidget(card)
        body = QVBoxLayout(card)
        body.setContentsMargins(24, 22, 24, 20)
        body.setSpacing(10)

        title = QLabel("Set up Shazify")
        title.setFont(QFont(".AppleSystemUIFont", 20, QFont.Weight.Bold))
        body.addWidget(title)
        blurb = QLabel(
            "Grant these once so Shazify can read Spotify, catch ⌘⇧D / ⌘⇧A, and convert audio "
            "without failing mid-download."
        )
        blurb.setWordWrap(True)
        blurb.setStyleSheet("color:rgba(255,255,255,0.55);")
        body.addWidget(blurb)
        body.addSpacing(6)

        self._spotify_status = QLabel("Spotify Automation — needed")
        self._access_status = QLabel("Accessibility (⌘⇧D / ⌘⇧A) — optional")
        self._ffmpeg_status = QLabel("FFmpeg — checking…")
        for label in (self._spotify_status, self._access_status, self._ffmpeg_status):
            label.setStyleSheet("color:rgba(255,255,255,0.78);")
            body.addWidget(label)

        body.addSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(8)
        spotify_btn = QPushButton("Allow Spotify")
        spotify_btn.setObjectName("ghost")
        spotify_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        spotify_btn.clicked.connect(self._request_spotify)
        row.addWidget(spotify_btn)
        access_btn = QPushButton("Open Accessibility")
        access_btn.setObjectName("ghost")
        access_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        access_btn.clicked.connect(self._open_accessibility)
        row.addWidget(access_btn)
        body.addLayout(row)

        done = QPushButton("Continue")
        done.setObjectName("primary")
        done.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        done.setFixedHeight(44)
        done.clicked.connect(self.accept)
        body.addSpacing(8)
        body.addWidget(done)

        QTimer.singleShot(0, self._refresh_status)
        QTimer.singleShot(200, self._request_spotify)

    def _refresh_status(self) -> None:
        ffmpeg = get_ffmpeg_path()
        if ffmpeg:
            self._ffmpeg_status.setText(f"FFmpeg — ready ({ffmpeg})")
            self._ffmpeg_status.setStyleSheet("color:rgba(255,255,255,0.9);")
        else:
            self._ffmpeg_status.setText("FFmpeg — missing (brew install ffmpeg)")
            self._ffmpeg_status.setStyleSheet("color:rgba(255,210,210,0.9);")

    def _request_spotify(self) -> None:
        """Trigger the TCC Automation prompt via the bash bridge (not Python.app)."""
        self._spotify_status.setText("Spotify Automation — requesting…")
        try:
            import subprocess

            _ensure_macos_spotify_bridge()
            script = _nowplaying_helper_path()
            if script:
                subprocess.run(["/bin/bash", script], check=False, timeout=12)
            # Also open the Automation pane so the user can flip Shazify/osascript → Spotify.
            subprocess.Popen(
                [
                    "open",
                    "x-apple.systempreferences:com.apple.preference.security?Privacy_Automation",
                ]
            )
            self._spotify_status.setText(
                "Spotify Automation — turn on Shazify/osascript → Spotify, then OK"
            )
        except Exception as exc:
            self._spotify_status.setText(f"Spotify Automation — could not request ({exc})")

    def _open_accessibility(self) -> None:
        try:
            import subprocess

            subprocess.Popen(
                [
                    "open",
                    "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility",
                ]
            )
            self._access_status.setText(
                "Accessibility — enable Shazify, then return here"
            )
        except Exception as exc:
            self._access_status.setText(f"Accessibility — could not open Settings ({exc})")


# Main Window
class MainWindow(QMainWindow, Ui_MainWindow):
    # Marshal Spotify poll results onto the GUI thread (never QTimer from workers).
    _now_playing_ready = pyqtSignal(object)
    _now_playing_add_ready = pyqtSignal(object)

    def __init__(self):
        """MainWindow constructor"""
        super().__init__()
        self.setupUi(self)
        with contextlib.suppress(Exception):
            self.horizontalLayoutWidget_5.adjustSize()

        self.preview_panel = PreviewPanel(self.frame, self.SongDownloadprogress, self.centralwidget)
        self.preview_panel.add_requested.connect(self._add_now_playing_to_queue)
        self.preview_panel.download_requested.connect(self._download_now_playing)
        self.preview_panel.copy_requested.connect(self._copy_now_playing_link)
        self.preview_panel.auto_toggled.connect(self._set_auto_download)

        # Load persisted user config so format/quality/folder survive restarts
        self._config = load_config()
        self.download_path = self._config.get("download_path") or self._get_default_download_path()
        self._download_path_set = bool(self._config.get("download_path"))
        self._active_threads = []  # Keep references to running threads to prevent GC crashes
        self._is_downloading = False  # Track download state for stop button
        self._youtube_gate_dialog_open = False  # one actionable fix dialog per bot-gate wave
        self._queue: collections.deque[str] = collections.deque()
        self._link_rows: list = []
        self._current_link = ""
        self._live_now_playing: dict | None = None
        self._idle_placeholder = self.PlaylistLink.placeholderText()
        self._cancel_event = threading.Event()  # Event for cooperative thread cancellation
        # Auto-download: persist in config; retry failed tracks a few times.
        self._auto_download = bool(self._config.get("auto_download", False))
        self._auto_done_urls: set[str] = set()
        self._auto_retry_counts: dict[str, int] = {}
        self._auto_max_retries = 3
        self.preview_panel.set_auto_download(self._auto_download)

        self.PlaylistLink.returnPressed.connect(self._add_link_from_input)
        self.AddBtn.clicked.connect(self._add_link_from_input)
        self.DownloadListBtn.clicked.connect(self._on_download_list)
        self.ClearQueueBtn.clicked.connect(self._clear_active_list)
        # legacy alias used by older stop/download wiring
        self.DownloadBtn = self.DownloadListBtn
        self._history: list[dict] = []
        self._list_tab = 0  # 0=queue, 1=history
        self._load_history()
        if hasattr(self, "queueTab") and hasattr(self, "historyTab"):
            self.queueTab.clicked.connect(lambda: self._set_list_tab(0))
            self.historyTab.clicked.connect(lambda: self._set_list_tab(1))
            self._set_list_tab(0)

        self.showPreviewCheck.toggled.connect(self.show_preview)
        # on unless the user turned it off: an unticked box means files with no tags or cover
        self.AddMetaDataCheck.setChecked(bool(self._config.get("add_meta_tags", True)))
        self.AddMetaDataCheck.toggled.connect(self._remember_meta_tags)
        # Preview follows Spotify by default; remember user preference
        self.showPreviewCheck.blockSignals(True)
        self.showPreviewCheck.setChecked(bool(self._config.get("show_preview", True)))
        self.showPreviewCheck.blockSignals(False)
        if self.showPreviewCheck.isChecked():
            QTimer.singleShot(0, lambda: self.show_preview(True))

        if hasattr(self, "LinkToggleBtn"):
            self.LinkToggleBtn.toggled.connect(self._toggle_link_composer)

        self.Closed.clicked.connect(self.hide_to_tray)
        self.Select_Home.hide()
        self.SettingsBtn.clicked.connect(self.open_settings)
        QShortcut(QKeySequence("Ctrl+,"), self, activated=self.open_settings)  # cmd+, on macOS
        self.setAcceptDrops(True)
        self.setWindowTitle(APP_NAME)
        if hasattr(self, "title"):
            self.title.setText(APP_NAME)
        if hasattr(self, "brandLogo"):
            from shazify_ui import WHITE, shazify_mark_pixmap

            dpr = max(2.0, float(self.devicePixelRatioF() or 2.0))
            mark = shazify_mark_pixmap(28, ink=WHITE, tile=False, dpr=dpr)
            if not mark.isNull():
                self.brandLogo.setScaledContents(False)
                self.brandLogo.setPixmap(mark)
        if hasattr(self, "author") and APP_TAGLINE:
            self.author.setText(APP_TAGLINE)
        self._load_persisted_queue()
        self._refresh_queue_count()
        self._setup_inbox_watcher()
        self._setup_tray()
        self._setup_now_playing_hotkey()
        self._setup_now_playing_watch()
        if sys.platform == "darwin":
            QTimer.singleShot(0, _ensure_macos_spotify_bridge)

        # First launch: walk Automation / Accessibility / FFmpeg so later runs don't fail silently.
        if not bool(self._config.get("setup_completed")):
            QTimer.singleShot(700, self._maybe_show_permissions_setup)

        # check for a newer release in the background; fail-silent, shows a toast only if found
        self._update_thread = UpdateCheckThread(__version__)
        self._update_thread.update_available.connect(self._show_update_notifier)
        self._active_threads.append(self._update_thread)
        self._update_thread.start()

    def _maybe_show_permissions_setup(self) -> None:
        if bool(self._config.get("setup_completed")):
            return
        if QApplication.activeModalWidget() is not None:
            QTimer.singleShot(900, self._maybe_show_permissions_setup)
            return
        dlg = PermissionsSetupDialog(self)
        dlg.exec()
        self._config["setup_completed"] = True
        # Keep individual nudges from re-firing immediately after the wizard.
        self._config["hotkey_accessibility_nudge_shown"] = True
        save_config(self._config)
        self._config = load_config()

    @pyqtSlot(str, str)
    def _show_update_notifier(self, latest: str, url: str):
        if QApplication.activeModalWidget() is not None:
            # never stack on another toast; the check simply runs again next launch
            log.info("update notifier skipped: another modal dialog is active")
            return
        log.info("update available: %s -> %s; showing notifier", __version__, latest)
        UpdateNotifier(self, __version__, latest, url).exec()

    @pyqtSlot(int)
    def _maybe_show_star_prompt(self, count: int):
        """One-time star ask the moment the first song of the user's first
        run lands on disk. Skipped after a Stop (a beg right then reads as
        nagging). Deferred cases (update toast on screen) retry naturally
        when the next song lands - the flag only persists once the dialog
        actually shows, so the one shot is never burned silently."""
        if self._config.get("star_prompt_shown"):
            return
        # count ticks per finished track either way, so a fully failed run
        # would otherwise beg for a star having saved nothing
        if count - self._failed_track_count() < 1:
            return
        if self._cancel_event.is_set():
            return
        if QApplication.activeModalWidget() is not None:
            # never stack on the update notifier; the next landed song retries
            log.info("star prompt deferred: another modal dialog is active")
            return
        # persist before showing so a crash mid-dialog can never re-prompt
        self._config["star_prompt_shown"] = True
        save_config(self._config)
        log.info("first song landed - showing one-time star prompt")
        StarPromptNotifier(self).exec()

    def _get_default_download_path(self):
        """Get a sensible default download path that's writable."""
        # Try user's Music folder first
        home = os.path.expanduser("~")
        music_folder = os.path.join(home, "Music", "Shazify")

        # On Windows, Music might be in a different location
        if sys.platform == "win32":
            try:
                import winreg

                key = winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders",
                )
                music_folder = os.path.join(winreg.QueryValueEx(key, "My Music")[0], "Shazify")
                winreg.CloseKey(key)
            except Exception:
                music_folder = os.path.join(home, "Music", "Shazify")

        return music_folder

    def _ensure_download_path(self):
        """Ensure download path exists and is writable. Returns True if valid."""
        try:
            os.makedirs(self.download_path, exist_ok=True)
            # Test write access
            test_file = os.path.join(self.download_path, ".shazify_test")
            with open(test_file, "w") as f:
                f.write("test")
            os.remove(test_file)
            return True
        except OSError as exc:
            log.error("download path not writable: %s (%s)", self.download_path, exc)
            return False

    def _prompt_download_location(self):
        """Prompt user to select download location. Returns True if selected."""
        folder = QFileDialog.getExistingDirectory(
            self,
            "Select Download Folder",
            os.path.expanduser("~"),
            QFileDialog.Option.ShowDirsOnly | QFileDialog.Option.DontResolveSymlinks,
        )
        if folder:
            # Keep downloads contained in a "Shazify" subfolder, but avoid
            # creating nested Shazify/Shazify/... paths when the user picked
            # a folder that's already named Shazify.
            if os.path.basename(folder.rstrip(os.sep)) == "Shazify":
                self.download_path = folder
            else:
                self.download_path = os.path.join(folder, "Shazify")
            self._download_path_set = True
            self._config["download_path"] = self.download_path
            save_config(self._config)
            return True
        return False

    def _toggle_link_composer(self, show: bool):
        """Header link icon reveals / hides the paste row."""
        self.composer.setVisible(bool(show))
        if show:
            self.PlaylistLink.setFocus(Qt.FocusReason.ShortcutFocusReason)
            self.PlaylistLink.selectAll()
        else:
            self.PlaylistLink.clearFocus()

    def open_settings(self):
        """Full settings dialog: Interface, Downloads, Files, Matching, YouTube."""
        cfg_for_dialog = dict(self._config)
        cfg_for_dialog["download_path"] = self.download_path
        cfg_for_dialog["show_preview"] = self.showPreviewCheck.isChecked()
        cfg_for_dialog["auto_download"] = bool(
            getattr(self, "_auto_download", self._config.get("auto_download", False))
        )
        cfg_for_dialog["add_meta_tags"] = self.AddMetaDataCheck.isChecked()
        dialog = SettingsDialog(self, cfg_for_dialog)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            new = dialog.result_config()
            old_scale = self._config.get("ui_scale", "100")
            if new.get("download_path"):
                self.download_path = new["download_path"]
                self._download_path_set = True
            self._config.update({s.key: s.coerce(new.get(s.key, s.default)) for s in SETTINGS})
            self._config["download_path"] = self.download_path
            # Sync Interface toggles onto the (hidden) main-window checks
            preview_on = bool(self._config.get("show_preview", True))
            tags_on = bool(self._config.get("add_meta_tags", True))
            auto_on = bool(self._config.get("auto_download", False))
            self.showPreviewCheck.blockSignals(True)
            self.showPreviewCheck.setChecked(preview_on)
            self.showPreviewCheck.blockSignals(False)
            self.AddMetaDataCheck.blockSignals(True)
            self.AddMetaDataCheck.setChecked(tags_on)
            self.AddMetaDataCheck.blockSignals(False)
            self.show_preview(preview_on)
            self._remember_meta_tags(tags_on)
            self._set_auto_download(auto_on, persist=False)
            save_config(self._config)
            self.statusMsg.setText("Settings saved")
            if self._config.get("ui_scale") != old_scale:
                self._apply_new_ui_scale()

    def _apply_new_ui_scale(self):
        """A new window size needs a fresh process; offer one when nothing would be cut short."""
        if self._is_downloading or not self._ask_restart():
            self.statusMsg.setText("Window size applies when Shazify next opens")
            return
        if relaunch_app():
            QApplication.quit()
            return
        self.statusMsg.setText("Couldn't restart; the window size applies when Shazify next opens")

    def _ask_restart(self) -> bool:
        box = QMessageBox(self)
        box.setWindowTitle("Window size")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText("Restart Shazify now to apply the new window size?")
        restart = box.addButton("Restart now", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Later", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(restart)
        box.exec()
        return box.clickedButton() is restart

    @pyqtSlot()
    def on_returnButton(self):
        # If already downloading, stop the download
        if self._is_downloading:
            self._stop_download()
            return

        links = self.PlaylistLink.text().split()
        if not links:
            self.statusMsg.setText("Please enter a Spotify URL")
            return

        if not get_ffmpeg_path():
            if sys.platform == "win32":
                instructions = (
                    "Install FFmpeg on Windows using:\n"
                    "  winget install Gyan.FFmpeg\n"
                    "or\n"
                    "  choco install ffmpeg\n\n"
                    "Then restart Shazify."
                )
            elif sys.platform == "darwin":
                instructions = "Install FFmpeg on macOS using:\n  brew install ffmpeg"
            else:
                instructions = "Install FFmpeg on Linux using:\n  sudo apt install ffmpeg"
            self.statusMsg.setText("FFmpeg not found")
            QMessageBox.critical(
                self,
                "FFmpeg Required",
                f"FFmpeg is required for audio downloads and conversion but was not found on your system.\n\n{instructions}",
            )
            return

        problem = youtube_cookies_problem(
            cookies_file=self._config.get("cookies_file"),
            cookies_from_browser=self._config.get("cookies_from_browser"),
        )
        if problem:
            self.statusMsg.setText("YouTube cookies can't be used")
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Warning)
            box.setWindowTitle("YouTube Cookies")
            box.setText(problem[1])
            box.setInformativeText(
                "Fix this in Settings → YouTube cookies, or turn cookies Off there "
                "to download without them."
            )
            open_settings = box.addButton("Open Settings", QMessageBox.ButtonRole.AcceptRole)
            box.addButton(QMessageBox.StandardButton.Cancel)
            box.exec()
            if box.clickedButton() is open_settings:
                self.open_settings()
            return

        # ALWAYS prompt for download location on first download
        if not self._download_path_set:
            self.statusMsg.setText("Select download location...")
            if not self._prompt_download_location():
                self.statusMsg.setText("Download cancelled - no folder selected")
                return

        # Verify the selected path is still writable
        if not self._ensure_download_path():
            self.statusMsg.setText("Cannot write to download folder")
            QMessageBox.warning(
                self,
                "Invalid Download Location",
                f"Cannot write to:\n{self.download_path}\n\nPlease select a different folder.",
            )
            if not self._prompt_download_location():
                return

        bad = self._invalid_links(links)
        if bad:
            self.statusMsg.setText(f"Not a Spotify playlist, album or track link: {bad[0]}")
            return
        self._queue.extend(u for u in dict.fromkeys(links) if u != links[0])
        self._start_download(links[0])

    @staticmethod
    def _invalid_links(links: list[str]) -> list[str]:
        bad = []
        for link in links:
            try:
                url_type, item_id = detect_spotify_url_type(link)
            except ValueError:
                url_type, item_id = "unknown", None
            if url_type == "unknown" or not item_id:
                bad.append(link)
        return bad

    def _on_link_entered(self):
        """Enter starts a download, or queues the link while one is running."""
        if not self._is_downloading:
            self.on_returnButton()
            return
        links = self.PlaylistLink.text().split()
        if not links:
            return
        if self._cancel_event.is_set():
            self.statusMsg.setText("Stopping - add links again once it finishes")
            return
        bad = self._invalid_links(links)
        if bad:
            self.statusMsg.setText(f"Not a Spotify playlist, album or track link: {bad[0]}")
            return
        new = [u for u in dict.fromkeys(links) if u != self._current_link and u not in self._queue]
        self._queue.extend(new)
        self.PlaylistLink.clear()
        self.statusMsg.setText(
            f"Queued {len(new)} link(s), {len(self._queue)} waiting"
            if new
            else "That link is already downloading or queued"
        )
        self._update_queue_hint()

    def dragEnterEvent(self, event):
        mime = event.mimeData()
        if mime.hasUrls() or mime.hasText():
            event.acceptProposedAction()

    def dropEvent(self, event):
        """A link dragged in from a browser or the Spotify app goes into the list."""
        mime = event.mimeData()
        links = [url.toString() for url in mime.urls()] or mime.text().split()
        if not links:
            return
        event.acceptProposedAction()
        added = 0
        for link in links:
            if self.add_queue_item(link):
                added += 1
        self.set_status(
            f"Added {added} link(s) to list" if added else "No new links added",
            "info" if added else "error",
        )

    def _update_queue_hint(self):
        if not self._is_downloading:
            hint = "Paste Spotify URL"
        elif self._queue:
            hint = f"{len(self._queue)} more in download pipeline"
        else:
            hint = "Downloading… ⌘⇧A still adds to the list"
        self.PlaylistLink.setPlaceholderText(hint)
        self._refresh_queue_count()

    def _start_download(self, spotify_url: str):
        try:
            # Validate URL type
            url_type, _ = detect_spotify_url_type(spotify_url)
            self.set_status(f"Downloading {url_type}…", "working")

            # Reset cancel event and set downloading state
            self._cancel_event = threading.Event()
            self._current_link = spotify_url
            self._is_downloading = True
            self._last_download_error = None
            self._mark_row_status(spotify_url, "downloading")
            self._set_download_busy(True)

            scraper_opts = scraper_kwargs_from(self._config)
            # Auto-download heals matching itself (closest match) without changing Settings.
            if getattr(self, "_auto_download", False):
                scraper_opts["loose_match"] = True
            self.scraper_thread = ScraperThread(
                spotify_url,
                self.download_path,
                cancel_event=self._cancel_event,
                **scraper_opts,
            )
            self.scraper_thread.progress_update.connect(self.update_progress)
            self.scraper_thread.finished.connect(self.thread_finished)
            self.scraper_thread.scraper.song_Album.connect(self.update_AlbumName)
            self.scraper_thread.scraper.song_meta.connect(self.update_song_META)
            self.scraper_thread.scraper.add_song_meta.connect(self.add_song_META)
            self.scraper_thread.scraper.dlprogress_signal.connect(self.update_song_progress)
            self.scraper_thread.scraper.Resetprogress_signal.connect(self.Reset_song_progress)
            self.scraper_thread.scraper.PlaylistCompleted.connect(
                self._on_playlist_completed
            )
            self.scraper_thread.scraper.error_signal.connect(
                self._on_download_error
            )
            self.scraper_thread.scraper.status_hint.connect(self.update_progress)
            self.scraper_thread.scraper.youtube_gate_signal.connect(
                self._on_youtube_gate
            )

            # Connect the count_updated signal to the update_counter slot
            self.scraper_thread.scraper.count_updated.connect(self.update_counter)
            # after update_counter so the label reads "1" before the prompt opens
            self.scraper_thread.scraper.count_updated.connect(self._maybe_show_star_prompt)

            self.scraper_thread.start()
            self._update_queue_hint()

        except ValueError as e:
            self.set_status(str(e), "error")
            self._mark_row_status(spotify_url, "failed")
            self._is_downloading = False
            self._set_download_busy(False)
            self._refresh_queue_count()

    def _set_download_busy(self, busy: bool, progress: int | None = None) -> None:
        """Idle Download CTA ↔ shaped progress button (no numeric percent)."""
        btn = getattr(self, "DownloadListBtn", None)
        if btn is None:
            return
        if hasattr(btn, "set_busy"):
            btn.set_busy(busy)
            if progress is not None and hasattr(btn, "set_progress"):
                btn.set_progress(progress)
            return
        btn.setText("Stop" if busy else "Download")
        btn.setEnabled(True if busy else btn.isEnabled())

    def _stop_download(self):
        """Stop the current download gracefully using cooperative cancellation."""
        dropped = len(self._queue)
        for url in list(self._queue):
            self._mark_row_status(url, "queued")
        self._queue.clear()
        if self._current_link:
            self._mark_row_status(self._current_link, "queued")
        self.set_status(
            f"Stopping download ({dropped} queued link(s) kept in list)..."
            if dropped
            else "Stopping download...",
            "working",
        )
        self.DownloadListBtn.setEnabled(False)

        # Signal cancellation via event (thread checks this periodically)
        self._cancel_event.set()

        if hasattr(self, "scraper_thread") and self.scraper_thread.isRunning():
            self.scraper_thread.request_cancel()
            # Thread will finish current track and exit; UI resets via thread_finished signal

    def thread_finished(self):
        """Reset UI state when download thread finishes."""
        finished_url = self._current_link
        cancelled = self._cancel_event.is_set()
        failed_count = self._failed_track_count()
        scrape_error = self._real_download_error(
            getattr(self, "_last_download_error", None)
        )
        ok_count = 0
        total_tracks = 0
        scraper = self._live_scraper()
        if scraper is not None:
            ok_count = max(int(getattr(scraper, "counter", 0) or 0) - failed_count, 0)
            total_tracks = int(getattr(scraper, "_total_tracks", 0) or 0)
        # Success = files saved (or already on disk) and no hard scrape error.
        # Partial playlist fails stay in the queue for resume/retry.
        run_ok = (
            (not cancelled)
            and (failed_count == 0)
            and (not scrape_error)
            and (ok_count > 0 or not bool(finished_url))
        )
        # Empty successful scrape (e.g. all tracks already present) still counts.
        if (
            not cancelled
            and failed_count == 0
            and not scrape_error
            and scraper is not None
            and int(getattr(scraper, "counter", 0) or 0) >= 0
            and total_tracks == 0
            and bool(finished_url)
        ):
            # counter may have been set to resume-skipped count
            run_ok = True
        run_failed = (not cancelled) and (not run_ok) and bool(finished_url)
        if finished_url:
            if cancelled:
                self._mark_row_status(finished_url, "queued")
            elif run_ok:
                self._auto_done_urls.add(finished_url)
                self._auto_retry_counts.pop(finished_url, None)
                self._mark_row_status(finished_url, "done")  # removes from queue
            else:
                self._mark_row_status(finished_url, "failed")
                # Auto mode: re-queue for retry before the rest of the pipeline.
                if getattr(self, "_auto_download", False) and not cancelled:
                    tries = self._auto_retry_counts.get(finished_url, 0)
                    if tries < self._auto_max_retries:
                        self._auto_retry_counts[finished_url] = tries + 1
                        self._queue = collections.deque(
                            [u for u in self._queue if u != finished_url]
                        )
                        self._queue.appendleft(finished_url)
                        row = self._row_for_url(finished_url)
                        if row is not None:
                            row.set_status("queued")
                        self.set_status(
                            f"Auto-retry {tries + 1}/{self._auto_max_retries}…",
                            "working",
                        )
        self._last_download_error = None
        if hasattr(self, "scraper_thread"):
            self.scraper_thread.deleteLater()  # Clean up the thread properly
        if self._queue and not cancelled:
            nxt = self._queue.popleft()
            # Hold the busy flag so Auto doesn't race-start another track.
            self._is_downloading = True
            self._current_link = nxt
            self._mark_row_status(nxt, "downloading")
            # Small delay helps YouTube rate-limits between auto retries.
            delay = 1200 if nxt in self._auto_retry_counts else 0
            QTimer.singleShot(delay, lambda u=nxt: self._start_download(u))
        else:
            self._is_downloading = False
            self._current_link = ""
            self._set_download_busy(False)
            self.DownloadListBtn.setEnabled(True)
            self._refresh_queue_count()
            # dock bounce or taskbar flash; qt does nothing when the window is already active
            QApplication.alert(self)
            if cancelled:
                self.set_status("Stopped — remaining items stayed in the list", "info")
            elif run_ok:
                self.set_status("List download finished", "success")
            elif finished_url:
                # Keep the real error; never overwrite it with a fake "finished".
                msg = scrape_error or (self.statusMsg.text() if hasattr(self, "statusMsg") else "")
                if (
                    not msg
                    or "finished" in msg.lower()
                    or "complete" in msg.lower()
                    or msg.lower().startswith("downloading")
                    or msg.lower().startswith("resuming")
                    or msg.lower().startswith("fetching")
                ):
                    if failed_count and ok_count:
                        msg = (
                            f"Finished with issues — {ok_count} saved, "
                            f"{failed_count} failed"
                            + (f" of {total_tracks}" if total_tracks else "")
                        )
                    elif failed_count:
                        msg = f"Download failed — {failed_count} track(s) could not be saved"
                    else:
                        msg = "Download failed — no audio file was saved"
                self.set_status(msg, "error")
        self._update_queue_hint()

    @staticmethod
    def _real_download_error(message: str | None) -> str:
        """Drop progress/success lines that must not mark the queue item failed."""
        text = (message or "").strip()
        if not text:
            return ""
        low = text.lower()
        if low.startswith(
            (
                "resuming:",
                "fetching track metadata",
                "closest match used",
                "downloading ",
                "scraping",
            )
        ):
            return ""
        if any(
            bit in low
            for bit in (
                "download complete",
                "already exists",
                "download cancelled",
                "list download finished",
            )
        ):
            return ""
        return text

    def _on_playlist_completed(self, message: str) -> None:
        """Completion can be success or failure — never force the success style."""
        text = (message or "").strip()
        kind = StatusBanner.infer_kind(text) if text else "info"
        if kind == "error":
            self._last_download_error = text
        elif kind == "success":
            # Don't let a prior progress/error leak into the next queue item.
            self._last_download_error = None
        self.set_status(text, kind)

    def _on_download_error(self, message: str) -> None:
        text = (message or "").strip()
        if text:
            self._last_download_error = text
        self.set_status(text, "error")

    def set_status(self, message: str, kind: str | None = None) -> None:
        """Push a status line; kind is inferred when omitted (error/success/working/info)."""
        if hasattr(self.statusMsg, "set_status"):
            self.statusMsg.set_status(message, kind)
        else:
            self.statusMsg.setText(message)

    @pyqtSlot(str)
    def _on_youtube_gate(self, message: str) -> None:
        """Offer a one-click path when YouTube's bot gate blocks the whole run."""
        if self._youtube_gate_dialog_open:
            return
        self._youtube_gate_dialog_open = True
        self.set_status("YouTube blocked this network — fix in Settings", "error")
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("YouTube bot check")
        box.setText("YouTube is blocking downloads from this network.")
        box.setInformativeText(message)
        open_settings = box.addButton(
            "Open Settings…", QMessageBox.ButtonRole.AcceptRole
        )
        box.addButton("Dismiss", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is open_settings:
            self.open_settings()
        self._youtube_gate_dialog_open = False

    def update_progress(self, message):
        self.set_status(message)

    @pyqtSlot(dict)
    def update_song_META(self, song_meta):
        """Update UI with current track info (called BEFORE download starts)."""
        cover = (song_meta.get("cover") or "").strip()
        title = (song_meta.get("title") or "").strip()
        artists = (song_meta.get("artists") or "").strip()
        # Keep preview open during download so the cover is visible on the card.
        if not self.preview_panel.is_open():
            self.showPreviewCheck.blockSignals(True)
            self.showPreviewCheck.setChecked(True)
            self.showPreviewCheck.blockSignals(False)
            self.show_preview(True)
        self.preview_panel.show_track(
            title,
            artists,
            song_meta.get("releaseDate", ""),
            cover,
            track_url=getattr(self, "_current_link", "") or "",
        )
        # Always fetch — do not depend on wanted_cover() which can skip mid-race.
        if cover:
            self._fetch_cover(cover, target="panel")

        # Keep the queue row label in sync (history then gets a real title).
        url = getattr(self, "_current_link", "") or ""
        if url and (title or artists):
            row = self._row_for_url(url)
            if row is not None:
                if title:
                    row.title = title
                    row._title.setText(row._headline())
                if artists:
                    row.artist = artists
                    row._sub.setText(row._subtitle())
                self._persist_queue()

        self.MainSongName.setText(title + (" - " + artists if artists else ""))
        # NOTE: Meta tags are written in add_song_META (after file exists), not here

    @pyqtSlot(dict)
    def add_song_META(self, song_meta):
        if self.AddMetaDataCheck.isChecked():
            meta_thread = WritingMetaTagsThread(song_meta, song_meta["file"])
            meta_thread.tags_success.connect(lambda x: self.statusMsg.setText(f"{x}"))
            self._active_threads.append(meta_thread)
            meta_thread.finished.connect(lambda: self._cleanup_thread(meta_thread))
            meta_thread.start()

    def _fetch_cover(self, cover_url: str, target: str = "auto"):
        """Fetch cover art for the preview panel."""
        if not cover_url:
            return
        thumb_thread = DownloadThumbnail(cover_url)

        def _deliver(url, image):
            if target in ("auto", "hero", "panel"):
                self.preview_panel.show_cover(url, image)

        thumb_thread.thumbnail_ready.connect(_deliver)
        self._active_threads.append(thumb_thread)
        thumb_thread.finished.connect(lambda: self._cleanup_thread(thumb_thread))
        thumb_thread.start()

    def _cleanup_thread(self, thread):
        """Remove finished thread from active list."""
        if thread in self._active_threads:
            self._active_threads.remove(thread)

    @pyqtSlot(str)
    def update_AlbumName(self, AlbumName):
        self.AlbumName.setText("Playlist Name : " + AlbumName)

    def _live_scraper(self):
        """The running scraper, or None once the thread is gone (qt raises
        RuntimeError on a deleted object, which outlives the python ref)."""
        try:
            return getattr(getattr(self, "scraper_thread", None), "scraper", None)
        except RuntimeError:
            return None

    def _failed_track_count(self) -> int:
        return len(getattr(self._live_scraper(), "_failed_tracks", []) or [])

    @pyqtSlot(int)
    def update_counter(self, count):
        scraper = self._live_scraper()
        total = getattr(scraper, "_total_tracks", 0) or 0
        failed = self._failed_track_count()
        # count is "tracks finished", not "tracks saved": a failure ticks it too
        text = f"Songs downloaded {max(0, count - failed)}"
        if total:
            text += f" of {total}"
        if failed:
            text += f" ({failed} failed)"
        self.set_status(text, "working" if self._is_downloading else "info")
        self._refresh_queue_count()

    @pyqtSlot(int)
    def update_song_progress(self, progress):
        self.preview_panel.set_progress(progress)
        self.SongDownloadprogress.setValue(progress)
        if self._is_downloading:
            self._set_download_busy(True, progress)
            current = self.MainSongName.text().strip()
            # Progress lives in the button shape — status stays text-only, no digits.
            if getattr(self.statusMsg, "_kind", "") in ("working", "info", "idle"):
                label = f"Downloading “{current}”" if current else "Downloading…"
                self.set_status(label, "working")

    @pyqtSlot(int)
    def Reset_song_progress(self, progress):
        self.preview_panel.set_progress(0)
        self.SongDownloadprogress.setValue(0)
        if self._is_downloading:
            self._set_download_busy(True, 0)

    # DRAGGLESS INTERFACE
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.m_drag = True
            self.m_DragPosition = event.globalPosition().toPoint() - self.pos()
            event.accept()
            self.setCursor(QCursor(Qt.CursorShape.ClosedHandCursor))

    def mouseMoveEvent(self, QMouseEvent):
        try:
            if Qt.MouseButton.LeftButton and self.m_drag:
                self.move(QMouseEvent.globalPosition().toPoint() - self.m_DragPosition)
                QMouseEvent.accept()
        except AttributeError:
            pass

    def mouseReleaseEvent(self, QMouseEvent):
        self.m_drag = False
        self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))

    def _remember_meta_tags(self, on: bool):
        self._config["add_meta_tags"] = on
        save_config(self._config)

    def _remember_show_preview(self, on: bool):
        self._config["show_preview"] = bool(on)
        save_config(self._config)

    def _setup_now_playing_hotkey(self):
        """⌘⇧D downloads now-playing; ⌘⇧A only queues it.

        macOS Services shortcuts are flaky (often silently dead after reboot). Shazify
        owns the hotkeys while it is running in the menu bar.
        """
        # Window-local Qt shortcuts (work when Shazify is key window)
        self._now_playing_dl_shortcut = QShortcut(QKeySequence("Ctrl+Shift+D"), self)
        self._now_playing_dl_shortcut.setContext(Qt.ShortcutContext.ApplicationShortcut)
        self._now_playing_dl_shortcut.activated.connect(self._download_now_playing)

        self._now_playing_add_shortcut = QShortcut(QKeySequence("Ctrl+Shift+A"), self)
        self._now_playing_add_shortcut.setContext(Qt.ShortcutContext.ApplicationShortcut)
        self._now_playing_add_shortcut.activated.connect(self._add_now_playing_to_queue)

        if sys.platform != "darwin":
            return
        # System-wide: NSEvent monitors as belt-and-suspenders
        QTimer.singleShot(200, self._install_global_now_playing_hotkey)

    def _install_global_now_playing_hotkey(self):
        if getattr(self, "_hotkey_ready", False):
            return
        # NSEvent only — Carbon RegisterEventHotKey segfaults under this PyQt build.
        monitor_ok = self._install_nsevent_hotkey_monitors()
        self._hotkey_ready = monitor_ok
        if monitor_ok:
            log.info("now-playing hotkeys armed (⌘⇧D download / ⌘⇧A queue via NSEvent)")
        else:
            log.warning("could not arm ⌘⇧D / ⌘⇧A; use menu bar → Download / Add now playing")

    def _install_nsevent_hotkey_monitors(self) -> bool:
        try:
            from AppKit import (
                NSEvent,
                NSEventModifierFlagCommand,
                NSEventModifierFlagDeviceIndependentFlagsMask,
                NSEventModifierFlagShift,
                NSKeyDownMask,
            )
        except Exception as exc:
            log.warning("NSEvent hotkey monitors unavailable: %s", exc)
            return False

        wanted = NSEventModifierFlagCommand | NSEventModifierFlagShift
        owner = self
        # ANSI keyCodes: A=0, D=2 — layout-independent
        _KEY_DOWNLOAD = 2
        _KEY_QUEUE = 0

        def _hotkey_action(event):
            try:
                mods = int(event.modifierFlags()) & int(
                    NSEventModifierFlagDeviceIndependentFlagsMask
                )
                if (mods & wanted) != wanted:
                    return None
                code = int(event.keyCode())
                chars = (event.charactersIgnoringModifiers() or "").lower()
                if code == _KEY_DOWNLOAD or chars == "d":
                    return owner._download_now_playing
                if code == _KEY_QUEUE or chars == "a":
                    return owner._add_now_playing_to_queue
            except Exception:
                return None
            return None

        def _local(event):
            action = _hotkey_action(event)
            if action is not None:
                QTimer.singleShot(0, action)
                return None
            return event

        def _global(event):
            action = _hotkey_action(event)
            if action is not None:
                QTimer.singleShot(0, action)

        try:
            self._hotkey_local_monitor = NSEvent.addLocalMonitorForEventsMatchingMask_handler_(
                NSKeyDownMask, _local
            )
            # Global monitor needs Accessibility for Python/Shazify.
            self._hotkey_global_monitor = NSEvent.addGlobalMonitorForEventsMatchingMask_handler_(
                NSKeyDownMask, _global
            )
            if self._hotkey_global_monitor is None:
                log.warning(
                    "global ⌘⇧D / ⌘⇧A needs Accessibility — enable Python/Shazify in "
                    "System Settings → Privacy & Security → Accessibility"
                )
                QTimer.singleShot(1200, self._nudge_accessibility_for_hotkey)
            return True
        except Exception as exc:
            log.warning("NSEvent monitors failed: %s", exc)
            return False

    def _nudge_accessibility_for_hotkey(self):
        """One soft prompt so ⌘⇧D / ⌘⇧A work while Spotify is focused."""
        cfg = getattr(self, "_config", None) or {}
        if cfg.get("hotkey_accessibility_nudge_shown"):
            return
        try:
            from PyQt6.QtWidgets import QMessageBox

            box = QMessageBox(self)
            box.setWindowTitle(APP_NAME)
            box.setText("Enable ⌘⇧D / ⌘⇧A anywhere?")
            box.setInformativeText(
                "To download (⌘⇧D) or queue (⌘⇧A) the playing Spotify track "
                "even when Shazify is in the background, turn on Accessibility for "
                "Python (or Shazify) in System Settings.\n\n"
                "You can always use the menu bar → Download / Add now playing."
            )
            box.setStandardButtons(
                QMessageBox.StandardButton.Open | QMessageBox.StandardButton.Cancel
            )
            box.setDefaultButton(QMessageBox.StandardButton.Open)
            if box.exec() == QMessageBox.StandardButton.Open:
                import subprocess

                subprocess.Popen(
                    [
                        "open",
                        "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility",
                    ]
                )
        except Exception as exc:
            log.info("accessibility nudge skipped: %s", exc)
        with contextlib.suppress(Exception):
            self._config["hotkey_accessibility_nudge_shown"] = True
            save_config(self._config)

    def _nowplaying_file_path(self) -> str:
        return os.path.join(_config_dir(), "nowplaying.json")

    def _read_nowplaying_file(self, max_age_s: float = 4.0) -> dict | None | object:
        """Prefer the bash bridge file so Python.app never needs Spotify Automation.

        Returns a track dict, {"_error": ...}, {"_idle": True} when the file is
        fresh but nothing is playing, or None when the file is missing/stale.
        """
        path = self._nowplaying_file_path()
        try:
            age = time.time() - os.path.getmtime(path)
            if age > max_age_s:
                return None
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return None
        if not isinstance(data, dict):
            return None
        if data.get("error") == "automation_denied":
            return {"_error": "automation_denied"}
        if not data.get("playing"):
            return {"_idle": True}
        url = (data.get("url") or "").strip()
        if not url:
            return {"_idle": True}
        return {
            "url": url,
            "title": (data.get("title") or "").strip(),
            "artist": (data.get("artist") or "").strip(),
            "cover": (data.get("cover") or "").strip(),
        }

    def _refresh_nowplaying_bridge(self) -> None:
        """Kick the shell helper once; safe if Automation is already granted to osascript."""
        import subprocess

        helper = _nowplaying_helper_path()
        if not helper:
            _ensure_macos_spotify_bridge()
            helper = _nowplaying_helper_path()
        if not helper:
            return
        with contextlib.suppress(Exception):
            subprocess.Popen(
                ["/bin/bash", helper],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )

    def _spotify_now_playing(self) -> dict | None:
        """Read Spotify's current track: url, title, artist, cover."""
        if sys.platform != "darwin":
            return None
        cached = self._read_nowplaying_file()
        if isinstance(cached, dict) and cached.get("_idle"):
            return None
        if cached is not None:
            return cached
        # Ask the bash bridge to refresh, then re-read (avoids Python→Spotify TCC).
        self._refresh_nowplaying_bridge()
        time.sleep(0.35)
        cached = self._read_nowplaying_file(max_age_s=8.0)
        if isinstance(cached, dict) and cached.get("_idle"):
            return None
        if cached is not None:
            return cached
        # Do not call osascript from Python.app — it hangs on Automation prompts
        # and freezes the poll loop. The bash bridge owns Spotify access.
        return None

    def _setup_now_playing_watch(self):
        """While Shazify is open, keep hero + preview synced to Spotify."""
        self._now_playing_poll_busy = False
        self._spotify_auth_nudge_shown = False
        self._now_playing_ready.connect(self._apply_now_playing_preview)
        self._now_playing_add_ready.connect(self._finish_now_playing_add)
        self._now_playing_timer = QTimer(self)
        self._now_playing_timer.setInterval(800)
        self._now_playing_timer.timeout.connect(self._poll_now_playing_for_preview)
        self._now_playing_timer.start()
        QTimer.singleShot(0, self._poll_now_playing_for_preview)
        QTimer.singleShot(350, self._poll_now_playing_for_preview)
        QTimer.singleShot(1200, self._poll_now_playing_for_preview)

    def _poll_now_playing_for_preview(self):
        if getattr(self, "_now_playing_poll_busy", False):
            return
        self._now_playing_poll_busy = True

        def work():
            result = None
            try:
                result = self._spotify_now_playing()
            finally:
                self._now_playing_ready.emit(result)

        threading.Thread(target=work, daemon=True).start()

    def _apply_now_playing_preview(self, result: dict | None):
        self._now_playing_poll_busy = False
        if isinstance(result, dict) and result.get("_error") == "automation_denied":
            self.set_status("Allow Shazify → Spotify in Automation", "error")
            self.preview_panel.set_playing(False)
            if not getattr(self, "_spotify_auth_nudge_shown", False):
                self._spotify_auth_nudge_shown = True
                QTimer.singleShot(600, self._nudge_spotify_automation)
            return
        if not result or result.get("_error"):
            self.preview_panel.set_playing(False)
            return
        prev = getattr(self, "_live_now_playing", None) or {}
        changed = (
            prev.get("url") != result.get("url")
            or prev.get("title") != result.get("title")
            or prev.get("cover") != result.get("cover")
        )
        self._live_now_playing = result
        # During a manual/auto download keep the download cover on the card,
        # but still notice track changes so Auto can queue the next song.
        if getattr(self, "_is_downloading", False):
            self.preview_panel.set_playing(True)
            if changed and getattr(self, "_auto_download", False):
                self._auto_handle_track(result)
            return
        # Preview owns now-playing — open and fill it
        if not self.preview_panel.is_open():
            self.showPreviewCheck.blockSignals(True)
            self.showPreviewCheck.setChecked(True)
            self.showPreviewCheck.blockSignals(False)
            self.show_preview(True)
        if (
            changed
            or not self.preview_panel._cover.has_image()
            or not self.preview_panel.track_url()
        ):
            self.preview_panel.show_track(
                result.get("title", ""),
                result.get("artist", ""),
                "",
                result.get("cover", ""),
                track_url=result.get("url", ""),
            )
            self._fetch_cover(result.get("cover", ""), target="panel")
        # Soft glass equalizer only while Spotify is actively playing.
        self.preview_panel.set_playing(True)
        if changed:
            self.set_status(result.get("title") or "Playing", "info")
            if getattr(self, "_auto_download", False):
                self._auto_handle_track(result)

    def _nudge_spotify_automation(self):
        """Point the user at macOS Automation so Shazify can read Spotify."""
        try:
            import subprocess

            subprocess.Popen(
                [
                    "open",
                    "x-apple.systempreferences:com.apple.preference.security?Privacy_Automation",
                ]
            )
        except Exception as exc:
            log.info("automation settings open failed: %s", exc)

    def _preview_track(self) -> dict | None:
        """Live Spotify track, or whatever the preview panel is showing."""
        live = getattr(self, "_live_now_playing", None) or {}
        if live.get("url"):
            return live
        url = self.preview_panel.track_url()
        if not url:
            return None
        return {
            "url": url,
            "title": self.preview_panel._title.text()
            if self.preview_panel._title.text() != PreviewPanel.EMPTY_TITLE
            else "",
            "artist": self.preview_panel._artist.text()
            if self.preview_panel._artist.text() != PreviewPanel.EMPTY_HINT
            else "",
            "cover": "",
        }

    def _set_auto_download(self, on: bool, persist: bool = True) -> None:
        """Preview Auto button + Settings share the same persisted flag."""
        on = bool(on)
        self._auto_download = on
        self._config["auto_download"] = on
        self.preview_panel.set_auto_download(on)
        if persist:
            save_config(self._config)
        if on:
            self.set_status("Auto-download on — new tracks download themselves", "success")
            # Ensure preview is open so the toggle stays visible.
            if not self.preview_panel.is_open():
                self.showPreviewCheck.blockSignals(True)
                self.showPreviewCheck.setChecked(True)
                self.showPreviewCheck.blockSignals(False)
                self.show_preview(True)
            live = getattr(self, "_live_now_playing", None) or self._preview_track()
            if live and live.get("url"):
                self._auto_handle_track(live)
        else:
            self.set_status("Auto-download off", "info")

    def _auto_handle_track(self, track: dict | None) -> None:
        """Queue/start a now-playing track when Auto is enabled."""
        if not getattr(self, "_auto_download", False) or not track:
            return
        url = (track.get("url") or "").strip()
        if not url:
            return
        if url in self._auto_done_urls:
            return
        if url == getattr(self, "_current_link", ""):
            return
        if url in self._queue:
            return
        # Already finished successfully this session (history) — skip.
        if any(
            (e.get("url") == url and e.get("ok"))
            for e in (getattr(self, "_history", None) or [])
        ):
            self._auto_done_urls.add(url)
            return

        if not self._download_path_set:
            self.set_status("Select download location for Auto…", "working")
            if not self._prompt_download_location():
                self.set_status("Auto-download needs a download folder", "error")
                return
        if not self._ensure_download_path():
            self.set_status("Cannot write to download folder", "error")
            return

        title = (track.get("title") or "").strip()
        artist = (track.get("artist") or "").strip()
        self.add_queue_item(url, title=title, artist=artist)
        label = f"{title} — {artist}" if title and artist else (title or url)
        if self._is_downloading:
            if url not in self._queue:
                self._queue.append(url)
            self.set_status(f"Auto-queued: {label}", "info")
            self._update_queue_hint()
            self._refresh_queue_count()
            return
        self.set_status(f"Auto-downloading: {label}", "working")
        self._start_download(url)

    @pyqtSlot()
    def _copy_now_playing_link(self):
        track = self._preview_track()
        url = (track or {}).get("url") or ""
        if not url:
            # Last chance: pull Spotify once more
            fresh = self._spotify_now_playing()
            if isinstance(fresh, dict) and fresh.get("url"):
                self._live_now_playing = fresh
                url = fresh["url"]
        if not url:
            self.set_status("No link to copy", "error")
            return
        QApplication.clipboard().setText(url)
        self.set_status("Link copied", "success")

    @pyqtSlot()
    def _download_now_playing(self):
        """Download the previewed Spotify track immediately."""
        if self._is_downloading:
            self.set_status("Already downloading — stop first", "info")
            return
        live = self._preview_track()
        if not live or not live.get("url"):
            fresh = self._spotify_now_playing()
            if isinstance(fresh, dict) and fresh.get("url"):
                live = fresh
                self._live_now_playing = fresh
        if not live or not live.get("url"):
            self.set_status("Nothing playing in Spotify", "error")
            return
        if not self._download_path_set:
            self.statusMsg.setText("Select download location...")
            if not self._prompt_download_location():
                self.set_status("Download cancelled", "info")
                return
        if not self._ensure_download_path():
            self.set_status("Cannot write to download folder", "error")
            return
        url = live["url"]
        title = live.get("title", "")
        artist = live.get("artist", "")
        self.add_queue_item(url, title=title, artist=artist)
        self._queue.clear()
        self._mark_row_status(url, "downloading")
        self.restore_from_tray()
        self._start_download(url)

    @pyqtSlot()
    def _add_now_playing_to_queue(self):
        """Push the live Spotify track (or last previewed one) onto the list."""
        live = getattr(self, "_live_now_playing", None)
        if live and live.get("url"):
            self._finish_now_playing_add(live)
            return
        if getattr(self, "_now_playing_busy", False):
            return
        self._now_playing_busy = True
        self.set_status("Reading Spotify…", "working")

        def work():
            result = self._spotify_now_playing()
            self._now_playing_add_ready.emit(result)

        threading.Thread(target=work, daemon=True).start()

    def _finish_now_playing_add(self, result):
        self._now_playing_busy = False
        if not result:
            self.set_status("Nothing playing in Spotify", "error")
            self.restore_from_tray()
            return
        if isinstance(result, tuple):
            url, title, artist = result[0], result[1], result[2]
            cover = result[3] if len(result) > 3 else ""
            result = {"url": url, "title": title, "artist": artist, "cover": cover}
        self._live_now_playing = result
        url = result["url"]
        title = result.get("title", "")
        artist = result.get("artist", "")
        added = self.add_queue_item(url, title=title, artist=artist)
        label = f"{title} — {artist}" if title and artist else (title or url)
        self.restore_from_tray()
        if added:
            self.set_status(f"Added to list: {label}", "success")
        else:
            self.set_status(f"Already in list: {label}", "info")

    def _setup_inbox_watcher(self):
        """Hotkey/script drops a URL into inbox.url; the window picks it up into the list."""
        self._inbox_dir = _config_dir()
        self._inbox_path = os.path.join(self._inbox_dir, "inbox.url")
        os.makedirs(self._inbox_dir, exist_ok=True)
        self._inbox_watcher = QFileSystemWatcher(self)
        if self._inbox_dir not in self._inbox_watcher.directories():
            self._inbox_watcher.addPath(self._inbox_dir)
        self._inbox_watcher.directoryChanged.connect(self._poll_inbox)
        self._inbox_timer = QTimer(self)
        self._inbox_timer.setInterval(700)
        self._inbox_timer.timeout.connect(self._poll_inbox)
        self._inbox_timer.start()
        QTimer.singleShot(0, self._poll_inbox)

    def _poll_inbox(self, *_args):
        path = getattr(self, "_inbox_path", "")
        if not path or not os.path.isfile(path):
            return
        try:
            with open(path, encoding="utf-8") as f:
                raw = f.read().strip()
            os.remove(path)
        except OSError:
            return
        if not raw:
            return
        title = artist = ""
        url = ""
        action = ""
        if raw.startswith("{"):
            try:
                payload = json.loads(raw)
                action = (payload.get("action") or "").strip().lower()
                url = (payload.get("url") or "").strip()
                title = (payload.get("title") or "").strip()
                artist = (payload.get("artist") or "").strip()
            except json.JSONDecodeError:
                url = ""
        if action == "show":
            self.restore_from_tray()
            return
        if not url:
            url = next((part for part in raw.split() if part.startswith("http")), "")
            if not url:
                url = next((part for part in raw.split() if part), "")
        if not url:
            return
        self.restore_from_tray()
        added = self.add_queue_item(url, title=title, artist=artist)
        label = title or url
        if artist and title:
            label = f"{title} — {artist}"
        if added:
            self.set_status(f"Added to list: {label}", "info")
            tray = getattr(self, "_tray", None)
            if tray is not None and hasattr(tray, "showMessage"):
                tray.showMessage(
                    APP_NAME,
                    f"Added · {label}",
                    QSystemTrayIcon.MessageIcon.Information,
                    1800,
                )
        else:
            self.set_status(f"Already in list: {label}", "info")

    def _set_list_tab(self, index: int) -> None:
        """Switch Queue / History text tabs — one list area underneath."""
        self._list_tab = 0 if index <= 0 else 1
        if hasattr(self, "listTabs"):
            self.listTabs.setCurrentIndex(self._list_tab)
        for btn, active in (
            (getattr(self, "queueTab", None), self._list_tab == 0),
            (getattr(self, "historyTab", None), self._list_tab == 1),
        ):
            if btn is None:
                continue
            btn.setProperty("active", "true" if active else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
            btn.update()
        self._refresh_clear_enabled()

    def _refresh_clear_enabled(self) -> None:
        if not hasattr(self, "ClearQueueBtn"):
            return
        if getattr(self, "_list_tab", 0) == 1:
            n = len(getattr(self, "_history", []) or [])
            self.ClearQueueBtn.setEnabled(n > 0)
        else:
            n = len(getattr(self, "_link_rows", []) or [])
            self.ClearQueueBtn.setEnabled(n > 0 and not self._is_downloading)

    def _clear_active_list(self) -> None:
        if getattr(self, "_list_tab", 0) == 1:
            self._clear_history()
        else:
            self._clear_queue_list()

    def _refresh_queue_count(self):
        n = len(getattr(self, "_link_rows", []) or [])
        pending = sum(
            1 for row in self._link_rows if row.status in ("queued", "failed")
        )
        if hasattr(self, "queueCount"):
            self.queueCount.setText(str(n))
        if hasattr(self, "queueStack"):
            # 0 = empty state, 1 = list
            self.queueStack.setCurrentIndex(0 if n == 0 else 1)
        self._refresh_clear_enabled()
        if hasattr(self, "DownloadListBtn") and not self._is_downloading:
            self.DownloadListBtn.setEnabled(pending > 0)
            self._set_download_busy(False)
            self.DownloadListBtn.setEnabled(pending > 0)
        self._persist_queue()

    def _persist_queue(self):
        """Keep the download list on disk so it survives relaunches."""
        try:
            items = []
            for row in getattr(self, "_link_rows", []) or []:
                status = getattr(row, "status", "queued")
                # Keep unfinished work; drop finished downloads from the saved list
                if status in ("done",):
                    continue
                items.append(
                    {
                        "url": row.url,
                        "title": getattr(row, "title", "") or "",
                        "artist": getattr(row, "artist", "") or "",
                        "status": "queued" if status == "downloading" else status,
                    }
                )
            path = _queue_path()
            os.makedirs(os.path.dirname(path), exist_ok=True)
            fd, tmp = tempfile.mkstemp(
                dir=os.path.dirname(path), prefix="queue-", suffix=".tmp"
            )
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"version": 1, "items": items}, f, indent=2)
            os.replace(tmp, path)
        except (OSError, TypeError, ValueError) as exc:
            log.warning("could not save queue: %s", exc)

    def _load_persisted_queue(self):
        path = _queue_path()
        if not os.path.isfile(path):
            return
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError):
            return
        items = data.get("items") if isinstance(data, dict) else None
        if not isinstance(items, list):
            return
        restored = 0
        for entry in items:
            if not isinstance(entry, dict):
                continue
            url = (entry.get("url") or "").strip()
            if not url:
                continue
            if self.add_queue_item(
                url,
                title=(entry.get("title") or "").strip(),
                artist=(entry.get("artist") or "").strip(),
                persist=False,
            ):
                restored += 1
        if restored:
            self.set_status(f"{restored} saved", "info")

    def add_queue_item(
        self,
        url: str,
        title: str = "",
        artist: str = "",
        persist: bool = True,
    ) -> bool:
        """Append a Spotify URL to the visual queue. Returns False if duplicate."""
        url = (url or "").strip()
        if not url:
            return False
        if any(row.url == url for row in self._link_rows):
            return False
        bad = self._invalid_links([url])
        if bad:
            self.set_status(f"Not a Spotify playlist, album or track link: {url}", "error")
            return False
        row = QueueRow(url, title=title, artist=artist)
        row.removed = self._remove_queue_row
        row.retried = self._retry_queue_row
        item = QListWidgetItem(self.QueueList)
        item.setSizeHint(row.sizeHint())
        self.QueueList.addItem(item)
        self.QueueList.setItemWidget(item, row)
        self._link_rows.append(row)
        if persist:
            self._refresh_queue_count()
        else:
            # avoid recursive persist while bulk-loading
            n = len(self._link_rows)
            if hasattr(self, "queueStack"):
                self.queueStack.setCurrentIndex(0 if n == 0 else 1)
            if hasattr(self, "queueCount"):
                self.queueCount.setText(str(n))
            if hasattr(self, "DownloadListBtn") and not self._is_downloading:
                pending = sum(
                    1 for r in self._link_rows if r.status in ("queued", "failed")
                )
                self.DownloadListBtn.setEnabled(pending > 0)
            if hasattr(self, "ClearQueueBtn"):
                self.ClearQueueBtn.setEnabled(n > 0 and not self._is_downloading)
        return True

    def _remove_queue_row(self, row):
        if row.status == "downloading":
            return
        for i in range(self.QueueList.count()):
            item = self.QueueList.item(i)
            if self.QueueList.itemWidget(item) is row:
                self.QueueList.takeItem(i)
                break
        if row in self._link_rows:
            self._link_rows.remove(row)
        self._refresh_queue_count()

    def _retry_queue_row(self, row):
        """Retry a failed queue row from the list."""
        if row is None or getattr(row, "status", "") != "failed":
            return
        self._retry_download(
            row.url,
            title=getattr(row, "title", "") or "",
            artist=getattr(row, "artist", "") or "",
        )

    def _retry_download(self, url: str, title: str = "", artist: str = ""):
        """Re-queue a failed Spotify URL and download (or append to the live pipeline)."""
        url = (url or "").strip()
        if not url:
            return
        row = self._row_for_url(url)
        if row is None:
            if not self.add_queue_item(url, title=title, artist=artist):
                row = self._row_for_url(url)
        if row is not None:
            if title and not row.title:
                row.title = title
                row._title.setText(row._headline())
            if artist and not row.artist:
                row.artist = artist
                row._sub.setText(row._subtitle())
            if row.status == "downloading":
                self.set_status("Already downloading this track", "info")
                return
            row.set_status("queued")

        self._set_list_tab(0)
        self._refresh_queue_count()

        if self._is_downloading:
            if url != self._current_link and url not in self._queue:
                self._queue.appendleft(url)
            self.set_status("Retry queued — starts after the current track", "info")
            self._update_queue_hint()
            return

        self.set_status("Retrying…", "working")
        self._set_download_busy(True, 0)
        self._start_download(url)

    def _clear_queue_list(self):
        if self._is_downloading:
            return
        self.QueueList.clear()
        self._link_rows.clear()
        self._refresh_queue_count()
        self.set_status("List cleared", "info")

    def _add_link_from_input(self):
        text = self.PlaylistLink.text().strip()
        if not text:
            # No paste needed — Add queues whatever Spotify is showing in preview
            self._add_now_playing_to_queue()
            return
        added_any = False
        for link in text.split():
            if self.add_queue_item(link):
                added_any = True
        self.PlaylistLink.clear()
        if added_any:
            self.set_status("Added to list", "info")

    def _on_download_list(self):
        if self._is_downloading:
            self._stop_download()
            return
        # Queued + failed (retry) — anything that still needs a download.
        pending = [
            row for row in self._link_rows if row.status in ("queued", "failed")
        ]
        if not pending:
            self.set_status("List is empty — add links first", "error")
            return
        # seed download pipeline from the visual queue
        urls = [row.url for row in pending]
        self._queue.clear()
        self._queue.extend(urls[1:])
        for url in urls[1:]:
            self._mark_row_status(url, "queued")
        self._set_download_busy(True, 0)
        self._start_download(urls[0])

    def _mark_row_status(self, url: str, status: str):
        row = None
        for candidate in self._link_rows:
            if candidate.url == url:
                candidate.set_status(status)
                row = candidate
                break
        if status in ("done", "failed") and row is not None:
            self._append_history(
                title=getattr(row, "title", "") or url,
                artist=getattr(row, "artist", "") or "",
                url=url,
                ok=(status == "done"),
            )
        # Successful downloads leave the queue (history keeps them); failures stay for retry.
        if status == "done" and row is not None:
            self._remove_queue_row(row)
            return
        self._refresh_queue_count()

    def _append_history(self, title: str, artist: str, url: str, ok: bool):
        entry = {
            "title": title,
            "artist": artist,
            "url": url,
            "ok": ok,
            "ts": int(time.time()),
        }
        self._history.insert(0, entry)
        self._history = self._history[:40]
        self._persist_history()
        self._render_history()

    def _persist_history(self):
        try:
            path = _history_path()
            os.makedirs(os.path.dirname(path), exist_ok=True)
            fd, tmp = tempfile.mkstemp(
                dir=os.path.dirname(path), prefix="history-", suffix=".tmp"
            )
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"version": 1, "items": self._history}, f, indent=2)
            os.replace(tmp, path)
        except (OSError, TypeError, ValueError) as exc:
            log.warning("could not save history: %s", exc)

    def _load_history(self):
        path = _history_path()
        self._history = []
        if not os.path.isfile(path):
            self._render_history()
            return
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            items = data.get("items") if isinstance(data, dict) else None
            if isinstance(items, list):
                self._history = [i for i in items if isinstance(i, dict)][:40]
        except (OSError, json.JSONDecodeError):
            self._history = []
        self._render_history()

    def _render_history(self):
        if not hasattr(self, "HistoryList"):
            return
        self.HistoryList.clear()
        if not self._history:
            item = QListWidgetItem("No downloads yet")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.HistoryList.addItem(item)
            self._refresh_clear_enabled()
            return
        for entry in self._history:
            ok = bool(entry.get("ok"))
            title = (entry.get("title") or "Track").strip()
            artist = (entry.get("artist") or "").strip()
            url = (entry.get("url") or "").strip()
            row = QueueRow(url, title=title, artist=artist)
            row.set_status("done" if ok else "failed")
            # Failed history rows get Retry; remove drops the history entry.
            row.retried = lambda r, e=entry: self._retry_history_entry(e)
            row.removed = lambda r, e=entry: self._remove_history_entry(e)
            item = QListWidgetItem(self.HistoryList)
            item.setSizeHint(row.sizeHint())
            item.setToolTip(url)
            self.HistoryList.addItem(item)
            self.HistoryList.setItemWidget(item, row)
        self._refresh_clear_enabled()

    def _retry_history_entry(self, entry: dict):
        """Retry a failed history item — puts it back on the queue and downloads."""
        if not isinstance(entry, dict) or entry.get("ok"):
            return
        url = (entry.get("url") or "").strip()
        if not url:
            self.set_status("Can't retry — no Spotify link saved", "error")
            return
        self._retry_download(
            url,
            title=(entry.get("title") or "").strip(),
            artist=(entry.get("artist") or "").strip(),
        )

    def _remove_history_entry(self, entry: dict):
        if entry in self._history:
            self._history.remove(entry)
            self._persist_history()
            self._render_history()

    def _clear_history(self):
        self._history = []
        self._persist_history()
        self._render_history()
        self.set_status("History cleared", "info")

    def _row_for_url(self, url: str):
        for row in self._link_rows:
            if row.url == url:
                return row
        return None

    def show_preview(self, checked: bool):
        self.preview_panel.set_open(checked)
        # Widen the frameless window so the side drawer is actually visible
        width = WINDOW_W + (PREVIEW_EXTRA_W if checked else 0)
        self.setFixedWidth(width)
        self._remember_show_preview(checked)
        if checked:
            live = getattr(self, "_live_now_playing", None) or {}
            if live:
                self.preview_panel.show_track(
                    live.get("title", ""),
                    live.get("artist", ""),
                    "",
                    live.get("cover", ""),
                    track_url=live.get("url", ""),
                )
            self._fetch_cover(
                self.preview_panel.wanted_cover() or live.get("cover", ""),
                target="panel",
            )
            QTimer.singleShot(0, self._poll_now_playing_for_preview)

    def _shazify_app_icon(self) -> QIcon:
        """Black tile + white Shazam-S mark (the Shazify brand glyph)."""
        from shazify_ui import shazify_mark_pixmap

        return QIcon(shazify_mark_pixmap(256, tile=True))

    def _menubar_icon_candidates(self) -> list[str]:
        """Preferred icon files for the menu-bar status item."""
        base = _config_dir()
        here = _bundle_root()
        # Repo/bundle assets first — never prefer stale solid-black drops in Support.
        return [
            os.path.join(here, "assets", "rachel.c@example.org"),
            os.path.join(here, "assets", "shazify-menubar.png"),
            os.path.join(here, "assets", "shazify-logo-white.png"),
            os.path.join(base, "rachel.c@example.org"),
            os.path.join(base, "shazify-menubar.png"),
            os.path.join(base, "shazify-logo-white.png"),
            os.path.join(base, "menubarTemplate22.png"),
            os.path.join(base, "menubarTemplate.png"),
        ]

    def _setup_tray(self):
        """Prefer native macOS NSStatusItem (always visible); Qt tray is fallback."""
        self.setWindowIcon(self._shazify_app_icon())
        self._tray = None
        self._status_item = None
        self._status_target = None
        self._status_image = None
        if sys.platform == "darwin":
            # Defer one tick so NSApp is fully up — early create can silently fail.
            QTimer.singleShot(0, self._install_native_status_item_safe)
            QTimer.singleShot(400, self._install_native_status_item_safe)
            return
        self._setup_qt_tray_fallback()

    def _install_native_status_item_safe(self):
        if getattr(self, "_status_item", None) is not None:
            return
        if self._setup_native_status_item():
            return
        log.warning("native status item failed; falling back to Qt tray")
        self._setup_qt_tray_fallback()

    def _setup_qt_tray_fallback(self):
        if getattr(self, "_tray", None) is not None and hasattr(self._tray, "show"):
            return
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        # Use the user's logo file if present
        icon = QIcon()
        for path in self._menubar_icon_candidates():
            if os.path.isfile(path):
                icon = QIcon(path)
                break
        if icon.isNull():
            icon = self._shazify_app_icon()
        self._tray = QSystemTrayIcon(icon, self)
        self._tray.setToolTip(APP_NAME)
        menu = QMenu()
        show_action = QAction(f"Open {APP_NAME}", self)
        show_action.triggered.connect(self.restore_from_tray)
        hide_action = QAction("Hide window", self)
        hide_action.triggered.connect(self.hide_to_tray)
        quit_action = QAction(f"Quit {APP_NAME}", self)
        quit_action.triggered.connect(self.exitprogram)
        menu.addAction(show_action)
        menu.addAction(hide_action)
        menu.addSeparator()
        menu.addAction(quit_action)
        self._tray.setContextMenu(menu)
        self._tray.activated.connect(self._on_tray_activated)
        self._tray.show()
        log.info("qt tray fallback shown")

    def _menubar_nsimage(self):
        """Black Shazify-S template glyph for the menu bar (never the solid-black drop)."""
        from AppKit import NSImage
        from Foundation import NSData
        from PyQt6.QtCore import QBuffer, QIODevice
        from PyQt6.QtGui import QColor
        from shazify_ui import shazify_mark_image

        baked = shazify_mark_image(36, ink=QColor(0, 0, 0), tile=False)
        if baked.isNull():
            return None, ""
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        baked.save(buf, "PNG")
        data = NSData.dataWithBytes_length_(bytes(buf.data()), buf.size())
        image = NSImage.alloc().initWithData_(data)
        if image is None:
            return None, ""
        image.setTemplate_(True)
        image.setSize_((18.0, 18.0))
        log.info("menubar glyph: vector mono mark")
        return image, "(shazify_mark_image)"

    def _setup_native_status_item(self) -> bool:
        """Spotify-style menu-bar icon: click toggles a popover under the icon."""
        global _SHAZIFY_STATUS_OWNER
        if ShazifyStatusTarget is None:
            log.warning("native status item unavailable: ShazifyStatusTarget missing")
            return False
        try:
            from AppKit import (
                NSEventMaskLeftMouseUp,
                NSEventMaskRightMouseUp,
                NSMenu,
                NSMenuItem,
                NSSquareStatusItemLength,
                NSStatusBar,
            )
        except Exception as exc:
            log.warning("native status item unavailable: %s", exc)
            return False

        # Drop a previous item if we're reinstalling (relaunch / recovery).
        old = getattr(self, "_status_item", None)
        if old is not None:
            with contextlib.suppress(Exception):
                NSStatusBar.systemStatusBar().removeStatusItem_(old)
            self._status_item = None

        try:
            image, png = self._menubar_nsimage()
        except Exception as exc:
            log.warning("menubar icon failed: %s", exc)
            return False
        if image is None:
            log.warning("menubar icon missing")
            return False

        _SHAZIFY_STATUS_OWNER = self
        target = ShazifyStatusTarget.alloc().init()
        bar = NSStatusBar.systemStatusBar()
        # Icon-only square — same footprint as Spotify / Now Playing.
        item = bar.statusItemWithLength_(NSSquareStatusItemLength)
        button = item.button()
        if button is None:
            log.warning("status item button is None")
            with contextlib.suppress(Exception):
                bar.removeStatusItem_(item)
            return False

        button.setImage_(image)
        button.setTitle_("")
        button.setToolTip_(APP_NAME)
        # Critical: do NOT setMenu_ — that steals left-click into a system menu.
        # Spotify opens a window under the icon instead.
        button.setTarget_(target)
        button.setAction_("toggle:")
        with contextlib.suppress(Exception):
            button.sendActionOn_(NSEventMaskLeftMouseUp | NSEventMaskRightMouseUp)

        # Context menu only (right-click) — Quit / Add / …
        menu = NSMenu.alloc().initWithTitle_(APP_NAME)
        open_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            f"Open {APP_NAME}", "show:", ""
        )
        open_item.setTarget_(target)
        menu.addItem_(open_item)
        _cmd_shift = 0
        with contextlib.suppress(Exception):
            from AppKit import NSEventModifierFlagCommand, NSEventModifierFlagShift

            _cmd_shift = NSEventModifierFlagCommand | NSEventModifierFlagShift

        download_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "Download now playing", "downloadNow:", "d"
        )
        if _cmd_shift:
            with contextlib.suppress(Exception):
                download_item.setKeyEquivalentModifierMask_(_cmd_shift)
        download_item.setTarget_(target)
        menu.addItem_(download_item)

        capture_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "Add now playing", "capture:", "a"
        )
        if _cmd_shift:
            with contextlib.suppress(Exception):
                capture_item.setKeyEquivalentModifierMask_(_cmd_shift)
        capture_item.setTarget_(target)
        menu.addItem_(capture_item)
        hide_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "Hide window", "hide:", ""
        )
        hide_item.setTarget_(target)
        menu.addItem_(hide_item)
        menu.addItem_(NSMenuItem.separatorItem())
        quit_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            f"Quit {APP_NAME}", "quit:", ""
        )
        quit_item.setTarget_(target)
        menu.addItem_(quit_item)

        with contextlib.suppress(Exception):
            item.setVisible_(True)
        # Fresh identity escapes ControlCenter blocklists on macOS 26 (Tahoe).
        with contextlib.suppress(Exception):
            item.setAutosaveName_("ShazifyStatusItem.v1")

        # Hard retain — PyObjC/Qt GC otherwise drops the status item.
        self._status_item = item
        self._status_target = target
        self._status_image = image
        self._status_menu = menu
        self._tray = item
        globals()["_SHAZIFY_STATUS_ITEM_RETAIN"] = (item, target, image, menu, bar)
        log.info(
            "native menu-bar status item installed (%s) visible=%s (spotify-style popover)",
            png,
            bool(item.isVisible()) if hasattr(item, "isVisible") else "?",
        )
        QTimer.singleShot(600, self._ensure_status_item_visible)
        QTimer.singleShot(1200, self._handoff_if_status_item_unsettled)
        return True

    def _status_item_frame(self):
        """Return (x, y, w, h) of the status button window, or None."""
        item = getattr(self, "_status_item", None)
        if item is None:
            return None
        try:
            button = item.button()
            win = button.window() if button is not None else None
            if win is None:
                return None
            f = win.frame()
            return (
                float(f.origin.x),
                float(f.origin.y),
                float(f.size.width),
                float(f.size.height),
            )
        except Exception:
            return None

    def _status_item_settled(self) -> bool:
        """True when ControlCenter actually laid the item into the menu bar.

        On macOS 26, a LaunchServices trampoline leaves the window at height 0
        (FB21015611) — item exists, isVisible=True, but nothing shows.
        """
        fr = self._status_item_frame()
        return bool(fr and fr[3] >= 10.0)

    def _handoff_if_status_item_unsettled(self) -> None:
        """If the icon never got a menu-bar slot, re-spawn outside the trampoline."""
        if self._status_item_settled():
            fr = self._status_item_frame()
            log.info("status item settled at %s", fr)
            return
        if os.environ.get("SHAZIFY_DETACHED") == "1" or os.environ.get("SHAZIFY_NO_HANDOFF") == "1":
            log.warning(
                "status item unsettled (frame=%s) but already detached — check "
                "System Settings → Menu Bar",
                self._status_item_frame(),
            )
            return
        log.warning(
            "status item unsettled (frame=%s) — handoff relaunch (macOS 26 trampoline bug)",
            self._status_item_frame(),
        )
        env = os.environ.copy()
        env["SHAZIFY_DETACHED"] = "1"
        try:
            import subprocess

            subprocess.Popen(  # noqa: S603
                [sys.executable, os.path.abspath(sys.argv[0]), *sys.argv[1:]],
                env=env,
                start_new_session=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception as exc:
            log.warning("handoff spawn failed: %s", exc)
            return
        QTimer.singleShot(0, QApplication.instance().quit)

    def _pop_status_context_menu(self) -> None:
        """Right-click menu under the status icon (Quit / Add / …)."""
        item = getattr(self, "_status_item", None)
        menu = getattr(self, "_status_menu", None)
        if item is None or menu is None:
            return
        try:
            from Foundation import NSMakePoint

            button = item.button()
            if button is None:
                return
            menu.popUpMenuPositioningItem_atLocation_inView_(
                None,
                NSMakePoint(0, button.bounds().size.height + 2),
                button,
            )
        except Exception as exc:
            log.info("status context menu failed: %s", exc)

    def _ensure_status_item_visible(self) -> None:
        item = getattr(self, "_status_item", None)
        if item is None:
            self._install_native_status_item_safe()
            return
        with contextlib.suppress(Exception):
            item.setVisible_(True)
        button = None
        with contextlib.suppress(Exception):
            button = item.button()
        if button is None or button.image() is None:
            log.warning("status item looks empty — reinstalling")
            self._status_item = None
            self._setup_native_status_item()
            return
        log.info("status item still up (image ok)")

    def _position_window_under_status_item(self) -> None:
        """Anchor the frameless card just below the menu-bar status icon."""
        item = getattr(self, "_status_item", None)
        if item is None:
            return
        try:
            from AppKit import NSScreen

            button = item.button()
            if button is None or button.window() is None:
                return
            ns_rect = button.window().convertRectToScreen_(button.frame())
            nsscreen = button.window().screen() or NSScreen.mainScreen()
            sf = nsscreen.frame()
            btn_center_x = float(ns_rect.origin.x) + float(ns_rect.size.width) / 2.0
            btn_bottom = float(ns_rect.origin.y)
            # Distance from top of this Cocoa screen to the bottom of the button
            from_top = (float(sf.origin.y) + float(sf.size.height)) - btn_bottom

            target = None
            for qs in QApplication.screens():
                g = qs.geometry()
                if abs(g.width() - int(sf.size.width)) <= 4 and abs(
                    g.x() - int(sf.origin.x)
                ) <= 4:
                    target = qs
                    break
            if target is None:
                from PyQt6.QtCore import QPoint
                from PyQt6.QtGui import QCursor

                target = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
            full = target.geometry()
            avail = target.availableGeometry()
            qt_btn_bottom = full.y() + int(from_top)

            # Ensure we know our size before placing
            self.adjustSize()
            fg = self.frameGeometry()
            w, h = fg.width(), fg.height()
            if w < 100 or h < 100:
                w, h = self.width(), self.height()
            x = int(btn_center_x - w / 2)
            y = int(qt_btn_bottom + 8)
            x = max(avail.left() + 6, min(x, avail.right() - w - 6))
            y = max(avail.top() + 6, min(y, avail.bottom() - h - 6))
            self.move(x, y)
        except Exception as exc:
            log.info("status item position failed: %s", exc)

    def _on_tray_activated(self, reason):
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.restore_from_tray()

    def _toggle_from_status_item(self):
        """Spotify-style: same icon click opens or closes the popover."""
        if self.isVisible() and not self.isMinimized() and self.isActiveWindow():
            self.hide_to_tray()
            return
        if self.isVisible() and not self.isMinimized():
            # Visible but not key — just re-anchor and focus
            self.restore_from_tray()
            return
        self.restore_from_tray()

    def hide_to_tray(self):
        """Keep running in the menu bar; window stays available via the status item."""
        if getattr(self, "_tray", None) is not None or getattr(self, "_status_item", None):
            self.hide()
            return
        self.showMinimized()

    def restore_from_tray(self):
        self._position_window_under_status_item()
        self.showNormal()
        self.raise_()
        self.activateWindow()
        # Re-anchor after show — frame size is final then
        QTimer.singleShot(0, self._position_window_under_status_item)
        with contextlib.suppress(Exception):
            from AppKit import NSApp

            NSApp.activateIgnoringOtherApps_(True)
        # Refresh now-playing the moment the card opens
        QTimer.singleShot(0, self._poll_now_playing_for_preview)

    def changeEvent(self, event):
        menubar = getattr(self, "_tray", None) is not None or getattr(self, "_status_item", None)
        if (
            event.type() == event.Type.WindowStateChange
            and self.isMinimized()
            and menubar
        ):
            QTimer.singleShot(0, self.hide_to_tray)
            event.accept()
            return
        super().changeEvent(event)

    def closeEvent(self, event):
        # red traffic-light / Alt-F4: park in the menu bar instead of quitting
        menubar = getattr(self, "_tray", None) is not None or getattr(self, "_status_item", None)
        if menubar and not getattr(self, "_force_quit", False):
            event.ignore()
            self.hide_to_tray()
            return
        super().closeEvent(event)

    def exitprogram(self):
        # QApplication.quit() unwinds the event loop cleanly so app.exec()
        # returns and the atexit session-end runs; sys.exit() inside a slot
        # raised SystemExit into qt's excepthook and logged a false crash
        self._force_quit = True
        with contextlib.suppress(Exception):
            if getattr(self, "_status_item", None) is not None:
                from AppKit import NSStatusBar

                NSStatusBar.systemStatusBar().removeStatusItem_(self._status_item)
                self._status_item = None
        if getattr(self, "_tray", None) is not None and hasattr(self._tray, "hide"):
            self._tray.hide()
        QApplication.quit()


# Main
if __name__ == "__main__":
    # Headless CLI dispatch (before any Qt/logging setup): a known first arg
    # routes to shazify_cli; anything else - including a bare double-click -
    # is the GUI, byte-identical to before. The alias makes the frozen
    # binary's __main__ and `import Spotify_Downloader` the same module.
    _cli_commands = ("download", "info", "status", "config", "doctor", "help")
    _arg1 = sys.argv[1] if len(sys.argv) > 1 else ""
    if _arg1 in _cli_commands or _arg1 in ("--version", "-V", "--help", "-h"):
        sys.modules.setdefault("Spotify_Downloader", sys.modules[__name__])
        import shazify_cli

        sys.exit(shazify_cli.main(sys.argv[1:]))
    if _arg1.isascii() and _arg1.isalpha():
        # a bare word is a command attempt, not launcher argv (macOS -psn_*,
        # file paths all carry non-letters); don't swallow it into a GUI launch
        import difflib

        close = difflib.get_close_matches(_arg1.lower(), _cli_commands, n=1)
        hint = f" (did you mean '{close[0]}'?)" if close else ""
        print(
            f"shazify: unknown command '{_arg1}'{hint}\nrun 'shazify --help' for usage",
            file=sys.stderr,
        )
        sys.exit(2)

    if GUI_IMPORT_ERROR is not None:
        print(
            f"shazify: the desktop window can't start here ({GUI_IMPORT_ERROR})\n"
            "the command line needs no display: run 'shazify --help'",
            file=sys.stderr,
        )
        sys.exit(1)

    # Logging must never stop the app from launching (e.g. a locked-down or
    # read-only log dir). Failure here just means no log file this session.
    with contextlib.suppress(Exception):
        setup_logging()

    # sigint/sigterm: log WHICH signal killed us, then re-raise under
    # SIG_DFL. A default-action signal skips atexit and every hook (why
    # signal deaths never left a log line); this keeps instant-kill
    # semantics with no event-loop dependence, plus one forensic line.
    def _fatal_signal(sig, _frame):
        with contextlib.suppress(Exception):
            log.info("terminated by signal %s (ctrl+c or external)", signal.Signals(sig).name)
            logging.shutdown()
        signal.signal(sig, signal.SIG_DFL)
        os.kill(os.getpid(), sig)

    with contextlib.suppress(Exception):
        signal.signal(signal.SIGINT, _fatal_signal)
        signal.signal(signal.SIGTERM, _fatal_signal)
    # the saved window size rides qt's scale factor, which must be set before QApplication
    with contextlib.suppress(Exception):
        apply_ui_scale(load_config().get("ui_scale", "100"))
    # fixed-pixel ui overflows on fractional dpi without this (#64); PassThrough avoids
    # rounding 150%->100%. must precede QApplication. ref: doc.qt.io/qt-6/highdpi.html
    try:
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
    except Exception as exc:  # log so a scaling failure (rendering bugs) is diagnosable
        log.debug("high-dpi setup skipped: %s", exc)
    app = QApplication(sys.argv)
    # wake python every 200ms during exec() so a pending signal's handler runs
    # promptly (qt's c++ loop otherwise defers python signals until a qt slot)
    _signal_waker = QTimer()
    _signal_waker.start(200)
    _signal_waker.timeout.connect(lambda: None)
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)  # stay alive in the menu bar when hidden

    # One menu-bar GUI only: a second launch restores the live window and exits.
    _gui_window = {"win": None}

    def _activate_existing_gui() -> None:
        win = _gui_window["win"]
        if win is None:
            return
        QTimer.singleShot(0, win.restore_from_tray)

    if not claim_gui_singleton(app, _activate_existing_gui):
        log.info("Shazify already running — activating the existing window")
        sys.exit(0)

    # Create the status item WHILE still Regular. On macOS 26, swapping to
    # Accessory in the same turn as statusItemWithLength_ can land the item
    # on ControlCenter's blocked list (oMLX / Maccy reports).
    Screen = MainWindow()
    _gui_window["win"] = Screen
    Screen.setFixedHeight(WINDOW_H)
    Screen.setFixedWidth(WINDOW_W)
    Screen.setWindowFlags(Qt.WindowType.FramelessWindowHint)
    Screen.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    def _switch_to_accessory():
        with contextlib.suppress(Exception):
            from AppKit import NSApplication, NSApplicationActivationPolicyAccessory

            NSApplication.sharedApplication().setActivationPolicy_(
                NSApplicationActivationPolicyAccessory
            )

    QTimer.singleShot(300, _switch_to_accessory)
    # Spotify-style: live in the menu bar; click the icon to open under it.
    # Pass --show to open the card immediately (useful for debugging).
    start_shown = "--show" in sys.argv or os.environ.get("SHAZIFY_SHOW") == "1"
    if start_shown:
        Screen.show()
    else:
        Screen.hide_to_tray()
    sys.exit(app.exec())
