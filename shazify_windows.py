"""Windows helpers: global hotkeys + Spotify now-playing (no TCC-style prompts).

macOS needs Accessibility (hotkeys) and Automation (Spotify). Windows does not —
RegisterHotKey and SMTC work for a normal interactive desktop process with no
Privacy Settings toggles. Packaged AppContainer apps would declare
`globalMediaControl`; our PyInstaller exe is unpackaged Medium-IL, so that
capability does not apply.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
from typing import Callable

log = logging.getLogger("shazify.windows")

_HOTKEY_DL = 1
_HOTKEY_ADD = 2
WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
VK_A = 0x41
VK_D = 0x44


def is_windows() -> bool:
    return sys.platform == "win32"


def _user32():
    import ctypes

    return ctypes.windll.user32


def register_global_hotkeys(
    hwnd: int,
    *,
    on_download: Callable[[], None],
    on_queue: Callable[[], None],
) -> object | None:
    """Register Ctrl+Shift+D / Ctrl+Shift+A system-wide. Returns a filter to keep alive."""
    if not is_windows() or not hwnd:
        return None
    import ctypes
    from ctypes import wintypes

    from PyQt6.QtCore import QAbstractNativeEventFilter, QTimer

    user32 = _user32()
    mods = MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT
    ok_d = bool(user32.RegisterHotKey(wintypes.HWND(hwnd), _HOTKEY_DL, mods, VK_D))
    ok_a = bool(user32.RegisterHotKey(wintypes.HWND(hwnd), _HOTKEY_ADD, mods, VK_A))
    if not ok_d and not ok_a:
        log.warning("RegisterHotKey failed for Ctrl+Shift+D/A (maybe already taken)")
        return None

    callbacks = {}
    if ok_d:
        callbacks[_HOTKEY_DL] = on_download
    if ok_a:
        callbacks[_HOTKEY_ADD] = on_queue

    class _Filter(QAbstractNativeEventFilter):
        def nativeEventFilter(self, eventType, message):  # noqa: N802
            et = bytes(eventType) if not isinstance(eventType, (bytes, bytearray)) else eventType
            if et not in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
                return False, 0
            try:
                msg = ctypes.cast(int(message), ctypes.POINTER(wintypes.MSG)).contents
            except (TypeError, ValueError, ctypes.ArgumentError):
                return False, 0
            if int(msg.message) != WM_HOTKEY:
                return False, 0
            cb = callbacks.get(int(msg.wParam))
            if cb is not None:
                QTimer.singleShot(0, cb)
            return True, 1

        def unregister(self) -> None:
            with contextlib.suppress(Exception):
                user32.UnregisterHotKey(wintypes.HWND(hwnd), _HOTKEY_DL)
            with contextlib.suppress(Exception):
                user32.UnregisterHotKey(wintypes.HWND(hwnd), _HOTKEY_ADD)

    filt = _Filter()
    log.info(
        "windows hotkeys armed (Ctrl+Shift+D download=%s / Ctrl+Shift+A queue=%s)",
        ok_d,
        ok_a,
    )
    return filt


_PS_SMTC = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType = WindowsRuntime]
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
function Await($WinRtTask, $ResultType) {
  $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
  $netTask = $asTask.Invoke($null, @($WinRtTask))
  $netTask.Wait(-1) | Out-Null
  $netTask.Result
}
$mgr = Await ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager])
$session = $null
foreach ($s in $mgr.GetSessions()) {
  $id = [string]$s.SourceAppUserModelId
  if ($id -match 'Spotify') { $session = $s; break }
}
if (-not $session) { $session = $mgr.GetCurrentSession() }
if (-not $session) {
  @{ playing = $false } | ConvertTo-Json -Compress
  exit 0
}
$id = [string]$session.SourceAppUserModelId
if ($id -and ($id -notmatch 'Spotify')) {
  @{ playing = $false } | ConvertTo-Json -Compress
  exit 0
}
$info = Await ($session.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties])
$play = $session.GetPlaybackInfo()
$status = [string]$play.PlaybackStatus
$title = [string]$info.Title
$artist = [string]$info.Artist
$album = [string]$info.AlbumTitle
$playing = ($status -eq 'Playing' -or $status -eq 'Paused') -and $title
@{
  playing = [bool]$playing
  title = $title
  artist = $artist
  album = $album
  status = $status
  source = $id
} | ConvertTo-Json -Compress
"""


def _run_smtc_powershell(timeout: float = 8.0) -> dict | None:
    """Ask PowerShell for Spotify SMTC metadata (built into Windows 10/11)."""
    if not is_windows():
        return None
    try:
        completed = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                _PS_SMTC,
            ],
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.debug("SMTC powershell failed: %s", exc)
        return None
    raw = (completed.stdout or "").strip()
    if not raw:
        log.debug("SMTC powershell empty (rc=%s err=%s)", completed.returncode, completed.stderr[-200:])
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        log.debug("SMTC powershell bad json: %s", raw[:200])
        return None
    return data if isinstance(data, dict) else None


def resolve_spotify_track_url(title: str, artist: str = "", album: str = "") -> str:
    """Best-effort public search → open.spotify.com/track/… (no API key)."""
    import urllib.parse
    import urllib.request

    q = " ".join(p for p in (title, artist, album) if (p or "").strip()).strip()
    if not q:
        return ""
    # Prefer the track entity search path Spotify's web client uses.
    path_q = urllib.parse.quote(q)
    url = f"https://open.spotify.com/search/{path_q}/tracks"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "en-US,en;q=0.9",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            html = resp.read().decode("utf-8", "replace")
    except Exception as exc:
        log.debug("spotify search failed: %s", exc)
        return ""
    # First track href in the page / __NEXT_DATA__.
    m = re.search(r"https://open\.spotify\.com/track/([a-zA-Z0-9]{22})", html)
    if m:
        return f"https://open.spotify.com/track/{m.group(1)}"
    m = re.search(r"/track/([a-zA-Z0-9]{22})", html)
    if m:
        return f"https://open.spotify.com/track/{m.group(1)}"
    return ""


_resolve_cache: dict[str, tuple[float, str]] = {}
_RESOLVE_TTL = 120.0


def read_spotify_now_playing() -> dict | None:
    """Return {url,title,artist,cover} for the Spotify SMTC session, or None."""
    if not is_windows():
        return None
    meta = _run_smtc_powershell()
    if not meta or not meta.get("playing"):
        return None
    title = (meta.get("title") or "").strip()
    artist = (meta.get("artist") or "").strip()
    album = (meta.get("album") or "").strip()
    if not title:
        return None
    key = f"{title}|{artist}|{album}".casefold()
    now = time.time()
    cached = _resolve_cache.get(key)
    if cached and now - cached[0] < _RESOLVE_TTL and cached[1]:
        track_url = cached[1]
    else:
        track_url = resolve_spotify_track_url(title, artist, album)
        if track_url:
            _resolve_cache[key] = (now, track_url)
    if not track_url:
        # Still surface metadata so the UI isn't empty; download needs a URL.
        return {
            "url": "",
            "title": title,
            "artist": artist,
            "cover": "",
            "_needs_url": True,
        }
    return {
        "url": track_url,
        "title": title,
        "artist": artist,
        "cover": "",
    }


def write_nowplaying_file(path: str) -> None:
    """Mirror the macOS bridge: refresh nowplaying.json for the poller."""
    data = read_spotify_now_playing()
    payload: dict
    if not data:
        payload = {"playing": False}
    elif data.get("_needs_url") and not data.get("url"):
        payload = {
            "playing": True,
            "title": data.get("title") or "",
            "artist": data.get("artist") or "",
            "url": "",
            "error": "url_unresolved",
        }
    else:
        payload = {
            "playing": True,
            "title": data.get("title") or "",
            "artist": data.get("artist") or "",
            "url": data.get("url") or "",
            "cover": data.get("cover") or "",
        }
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def refresh_nowplaying_async(path: str) -> None:
    threading.Thread(target=write_nowplaying_file, args=(path,), daemon=True).start()
