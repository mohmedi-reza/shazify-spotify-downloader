"""Windows helpers: global hotkeys + Spotify now-playing (no TCC-style prompts).

macOS needs Accessibility (hotkeys) and Automation (Spotify). Windows does not —
RegisterHotKey and SMTC work for a normal interactive desktop process with no
Privacy Settings toggles. Packaged AppContainer apps would declare
`globalMediaControl`; our PyInstaller exe is unpackaged Medium-IL, so that
capability does not apply.

Now-playing pitfalls this module guards against:
- Store Spotify AUMID is ``SpotifyAB.SpotifyMusic_…!Spotify``, not only ``Spotify.exe``
- PlaybackStatus may arrive as an int enum (Playing=4, Paused=5), not a string
- open.spotify.com/search HTML is a SPA — no track ids in the first paint; resolve
  via Pathfinder GraphQL (web-player token). Never use api.spotify.com/v1/search
  with that anonymous token — Spotify 429-bans it for ~22h
- Spawning PowerShell every poll is slow; callers should prefer the bridge file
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
import urllib.parse
import urllib.request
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

_TRACK_URI_RE = re.compile(r"spotify:track:([a-zA-Z0-9]{22})")
_TRACK_URL_RE = re.compile(
    r"(?:https://open\.spotify\.com/track/|/track/)([a-zA-Z0-9]{22})"
)


def is_windows() -> bool:
    return sys.platform == "win32"


def _user32():
    import ctypes

    return ctypes.windll.user32


def register_global_hotkeys(
    hwnd: int = 0,
    *,
    on_download: Callable[[], None],
    on_queue: Callable[[], None],
) -> object | None:
    """Register Ctrl+Shift+D / Ctrl+Shift+A system-wide.

    Uses a dedicated message-only HWND so hotkeys keep working when the main
    window is hidden to the tray / recreated. ``hwnd`` is ignored (kept for
    call-site compatibility).
    """
    if not is_windows():
        return None
    import ctypes
    from ctypes import wintypes

    from PyQt6.QtCore import QAbstractNativeEventFilter, QTimer

    user32 = _user32()
    kernel32 = ctypes.windll.kernel32

    # Message-only window — survives tray hide and translucent HWND churn.
    LRESULT = ctypes.c_longlong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_long
    WNDPROC = ctypes.WINFUNCTYPE(
        LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
    )
    user32.DefWindowProcW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    user32.DefWindowProcW.restype = LRESULT

    @WNDPROC
    def _wnd_proc(h, msg, wparam, lparam):  # noqa: ANN001
        return user32.DefWindowProcW(h, msg, wparam, lparam)

    class_name = f"ShazifyHotkeySink_{os.getpid()}"

    class WNDCLASS(ctypes.Structure):
        _fields_ = [
            ("style", wintypes.UINT),
            ("lpfnWndProc", WNDPROC),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", wintypes.HINSTANCE),
            ("hIcon", wintypes.HICON),
            ("hCursor", wintypes.HANDLE),
            ("hbrBackground", wintypes.HBRUSH),
            ("lpszMenuName", wintypes.LPCWSTR),
            ("lpszClassName", wintypes.LPCWSTR),
        ]

    hinst = wintypes.HINSTANCE(kernel32.GetModuleHandleW(None))
    wndclass = WNDCLASS(
        0,
        _wnd_proc,
        0,
        0,
        hinst,
        None,
        None,
        None,
        None,
        class_name,
    )
    atom = user32.RegisterClassW(ctypes.byref(wndclass))
    if not atom:
        err = ctypes.GetLastError()
        if err not in (1410, 0):  # ERROR_CLASS_ALREADY_EXISTS
            log.warning("RegisterClassW failed for hotkey sink (%s)", err)

    # HWND_MESSAGE = (HWND)-3 — keep as void* so 64-bit sign-extends correctly.
    hwnd_message = ctypes.c_void_p(-3)
    sink = user32.CreateWindowExW(
        0,
        class_name,
        "ShazifyHotkeys",
        0,
        0,
        0,
        0,
        0,
        hwnd_message,
        None,
        hinst,
        None,
    )
    if not sink:
        # Fallback: caller's HWND if CreateWindowEx failed.
        sink = int(hwnd or 0)
        if not sink:
            log.warning(
                "could not create hotkey message window (GetLastError=%s)",
                ctypes.GetLastError(),
            )
            return None
    sink = wintypes.HWND(sink)

    mods = MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT
    ok_d = bool(user32.RegisterHotKey(sink, _HOTKEY_DL, mods, VK_D))
    ok_a = bool(user32.RegisterHotKey(sink, _HOTKEY_ADD, mods, VK_A))
    if not ok_d and not ok_a:
        # Retry without NOREPEAT — some hosts reject the combo with it set.
        mods = MOD_CONTROL | MOD_SHIFT
        ok_d = bool(user32.RegisterHotKey(sink, _HOTKEY_DL, mods, VK_D))
        ok_a = bool(user32.RegisterHotKey(sink, _HOTKEY_ADD, mods, VK_A))
    if not ok_d and not ok_a:
        log.warning(
            "RegisterHotKey failed for Ctrl+Shift+D/A (GetLastError=%s)",
            ctypes.GetLastError(),
        )
        with contextlib.suppress(Exception):
            user32.DestroyWindow(sink)
        return None

    callbacks = {}
    if ok_d:
        callbacks[_HOTKEY_DL] = on_download
    if ok_a:
        callbacks[_HOTKEY_ADD] = on_queue

    class _MSG(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND),
            ("message", wintypes.UINT),
            ("wParam", wintypes.WPARAM),
            ("lParam", wintypes.LPARAM),
            ("time", wintypes.DWORD),
            ("pt_x", wintypes.LONG),
            ("pt_y", wintypes.LONG),
        ]

    def _event_type_ok(eventType) -> bool:  # noqa: ANN001
        if isinstance(eventType, (bytes, bytearray)):
            et = bytes(eventType)
        elif hasattr(eventType, "data"):
            et = bytes(eventType.data())
        else:
            et = str(eventType).encode("utf-8", "replace")
        return et in (
            b"windows_generic_MSG",
            b"windows_dispatcher_MSG",
            b"windows_generic_MSG\x00",
        ) or b"windows_" in et

    class _Filter(QAbstractNativeEventFilter):
        # Keep sinks alive for the lifetime of the filter.
        _sink_hwnd = sink
        _wnd_proc_ref = _wnd_proc
        _wndclass_ref = wndclass

        def nativeEventFilter(self, eventType, message):  # noqa: N802
            if not _event_type_ok(eventType):
                return False, 0
            try:
                addr = int(message)
                msg = _MSG.from_address(addr)
            except (TypeError, ValueError, OverflowError):
                return False, 0
            if int(msg.message) != WM_HOTKEY:
                return False, 0
            cb = callbacks.get(int(msg.wParam))
            if cb is not None:
                QTimer.singleShot(0, cb)
            return True, 1

        def unregister(self) -> None:
            with contextlib.suppress(Exception):
                user32.UnregisterHotKey(self._sink_hwnd, _HOTKEY_DL)
            with contextlib.suppress(Exception):
                user32.UnregisterHotKey(self._sink_hwnd, _HOTKEY_ADD)
            with contextlib.suppress(Exception):
                user32.DestroyWindow(self._sink_hwnd)

    filt = _Filter()
    log.info(
        "windows hotkeys armed (Ctrl+Shift+D download=%s / Ctrl+Shift+A queue=%s)",
        ok_d,
        ok_a,
    )
    return filt


# Robust SMTC probe — Store + desktop AUMIDs, numeric PlaybackStatus, UTF-8 out,
# and optional spotify:track: URI leaked via Genres (some Spotify builds).
_PS_SMTC = r"""
$ErrorActionPreference = 'Stop'
$OutputEncoding = New-Object System.Text.UTF8Encoding $false
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}
function Emit($obj) { Write-Output ($obj | ConvertTo-Json -Compress -Depth 4) }
try {
  [void][Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime]
  [void][Windows.Foundation.IAsyncOperation`1,Windows.Foundation,ContentType=WindowsRuntime]
  Add-Type -AssemblyName System.Runtime.WindowsRuntime
} catch {
  Emit @{ playing = $false; error = 'winrt_unavailable' }
  exit 0
}
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
} | Select-Object -First 1)
if (-not $asTaskGeneric) {
  Emit @{ playing = $false; error = 'winrt_asTask_missing' }
  exit 0
}
function Await($WinRtTask, $ResultType) {
  $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
  $netTask = $asTask.Invoke($null, @($WinRtTask))
  $null = $netTask.Wait(-1)
  $netTask.Result
}
function Is-SpotifyId([string]$id) {
  if (-not $id) { return $false }
  return ($id -match '(?i)Spotify\.exe') -or ($id -match '(?i)^SpotifyAB\.SpotifyMusic_') -or ($id -match '(?i)Spotify')
}
try {
  $mgr = Await ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager])
} catch {
  Emit @{ playing = $false; error = 'smtc_request_failed' }
  exit 0
}
$session = $null
foreach ($s in @($mgr.GetSessions())) {
  $id = [string]$s.SourceAppUserModelId
  if (Is-SpotifyId $id) { $session = $s; break }
}
if (-not $session) {
  $cur = $mgr.GetCurrentSession()
  if ($cur -and (Is-SpotifyId ([string]$cur.SourceAppUserModelId))) { $session = $cur }
}
if (-not $session) {
  Emit @{ playing = $false }
  exit 0
}
$id = [string]$session.SourceAppUserModelId
$info = Await ($session.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties])
$play = $session.GetPlaybackInfo()
$statusValue = $play.PlaybackStatus
$status = [string]$statusValue
$isPlaying = ($status -eq 'Playing') -or ($statusValue.value__ -eq 4) -or ($status -eq 'Paused') -or ($statusValue.value__ -eq 5)
$title = if ($null -ne $info.Title) { [string]$info.Title } else { '' }
$artist = if ($null -ne $info.Artist) { [string]$info.Artist } else { '' }
$album = if ($null -ne $info.AlbumTitle) { [string]$info.AlbumTitle } else { '' }
$genres = ''
try { $genres = (@($info.Genres) | ForEach-Object { [string]$_ }) -join ' ' } catch {}
$uriHint = ''
if ($genres -match 'spotify:track:([a-zA-Z0-9]{22})') { $uriHint = $Matches[0] }
elseif ($genres -match '/track/([a-zA-Z0-9]{22})') { $uriHint = 'spotify:track:' + $Matches[1] }
$playing = [bool]($isPlaying -and $title)
Emit @{
  playing = $playing
  title = $title
  artist = $artist
  album = $album
  status = $status
  source = $id
  uri = $uriHint
  genres = $genres
}
"""


def _run_smtc_powershell(timeout: float = 6.0) -> dict | None:
    """Ask PowerShell for Spotify SMTC metadata (built into Windows 10/11)."""
    if not is_windows():
        return None
    # Prefer Windows PowerShell 5.1 — WinRT adapters are more reliable there
    # than on pwsh 7 for Media.Control in some installs.
    exe = "powershell"
    for candidate in (
        os.path.join(
            os.environ.get("SystemRoot", r"C:\Windows"),
            "System32",
            "WindowsPowerShell",
            "v1.0",
            "powershell.exe",
        ),
        "powershell.exe",
        "powershell",
    ):
        if candidate == "powershell" or candidate == "powershell.exe" or os.path.isfile(candidate):
            exe = candidate
            break
    try:
        completed = subprocess.run(
            [
                exe,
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
    # Some hosts prepend BOM / warnings — keep the last JSON object line.
    if raw and not raw.startswith("{"):
        for line in reversed(raw.splitlines()):
            line = line.strip()
            if line.startswith("{") and line.endswith("}"):
                raw = line
                break
    if not raw:
        log.debug(
            "SMTC powershell empty (rc=%s err=%s)",
            completed.returncode,
            (completed.stderr or "")[-300:],
        )
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        log.debug("SMTC powershell bad json: %s", raw[:240])
        return None
    return data if isinstance(data, dict) else None


_token_cache: tuple[float, str] = (0.0, "")
_TOKEN_TTL = 300.0
# Pathfinder persisted-query hash for searchTracks (rotates when Spotify redeploys).
# Seed from librespot / spotify-gql-registry; refresh from the registry at runtime.
_SEARCH_HASH_FALLBACK = (
    "b02683192a98dde7966b5e6655a79eeb62713eab703eda9902c932818dd52751"
)
_search_hash_cache: tuple[float, str] = (0.0, _SEARCH_HASH_FALLBACK)
_SEARCH_HASH_TTL = 86_400.0  # 24h
_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
)


def _spotify_web_token() -> str:
    """Anonymous web-player access token (no OAuth app). Cached ~5 min."""
    global _token_cache
    now = time.time()
    if _token_cache[1] and now - _token_cache[0] < _TOKEN_TTL:
        return _token_cache[1]
    headers = {
        "User-Agent": _UA,
        "Accept": "application/json",
        "App-Platform": "WebPlayer",
    }
    urls = (
        "https://open.spotify.com/get_access_token?reason=transport&productType=web_player",
        "https://open.spotify.com/get_access_token",
    )
    for url in urls:
        try:
            req = urllib.request.Request(url, headers=headers, method="GET")
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8", "replace"))
            token = (data.get("accessToken") or data.get("access_token") or "").strip()
            if token:
                _token_cache = (now, token)
                return token
        except Exception as exc:
            log.debug("spotify token via %s failed: %s", url, exc)
    # Fallback: scrape a public embed page's session token.
    try:
        embed = "https://open.spotify.com/embed/track/4PTG3Z6ehGkBFwjybzWkR8"
        req = urllib.request.Request(
            embed,
            headers={**headers, "Accept": "text/html"},
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            html = resp.read().decode("utf-8", "replace")
        m = re.search(r'"accessToken"\s*:\s*"([^"]+)"', html)
        if m:
            token = m.group(1).strip()
            _token_cache = (now, token)
            return token
    except Exception as exc:
        log.debug("spotify embed token scrape failed: %s", exc)
    return ""


def _pathfinder_search_hash() -> str:
    """Return a live searchTracks hash when possible; else the shipped fallback."""
    global _search_hash_cache
    now = time.time()
    if _search_hash_cache[1] and now - _search_hash_cache[0] < _SEARCH_HASH_TTL:
        return _search_hash_cache[1]
    url = (
        "https://raw.githubusercontent.com/Jigen-Ohtsusuki/"
        "spotify-gql-registry/main/hashes.json"
    )
    try:
        req = urllib.request.Request(url, headers={"User-Agent": _UA}, method="GET")
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
        h = (
            ((data.get("operations") or {}).get("searchTracks") or {}).get("hash") or ""
        ).strip()
        if re.fullmatch(r"[a-f0-9]{64}", h):
            _search_hash_cache = (now, h)
            return h
    except Exception as exc:
        log.debug("pathfinder hash refresh failed: %s", exc)
    _search_hash_cache = (now, _SEARCH_HASH_FALLBACK)
    return _SEARCH_HASH_FALLBACK


def _pathfinder_search_tracks(token: str, query: str, *, hash_value: str) -> list[dict]:
    """Query Spotify's web-player Pathfinder GraphQL (not rate-banned api.spotify.com)."""
    variables = {
        "searchTerm": query,
        "offset": 0,
        "limit": 5,
        "numberOfTopResults": 5,
        "includeAudiobooks": False,
        "includeArtistHasConcertsField": False,
        "includePreReleases": False,
        "includeAuthors": False,
    }
    body = json.dumps(
        {
            "variables": variables,
            "operationName": "searchTracks",
            "extensions": {
                "persistedQuery": {"version": 1, "sha256Hash": hash_value},
            },
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        "https://api-partner.spotify.com/pathfinder/v2/query",
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": _UA,
            "App-Platform": "WebPlayer",
            "Origin": "https://open.spotify.com",
            "Referer": "https://open.spotify.com/",
        },
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        data = json.loads(resp.read().decode("utf-8", "replace"))
    if not isinstance(data, dict):
        return []
    if data.get("errors") and not data.get("data"):
        # Stale persisted hash → force refresh next call.
        global _search_hash_cache
        _search_hash_cache = (0.0, _SEARCH_HASH_FALLBACK)
        log.debug("pathfinder errors: %s", data.get("errors"))
        return []
    items = (
        ((data.get("data") or {}).get("searchV2") or {})
        .get("tracksV2", {})
        .get("items")
        or []
    )
    out: list[dict] = []
    for wrap in items:
        if not isinstance(wrap, dict):
            continue
        d = ((wrap.get("item") or {}).get("data")) or {}
        if not isinstance(d, dict):
            continue
        uri = (d.get("uri") or "").strip()
        m = _TRACK_URI_RE.search(uri)
        if not m:
            continue
        arts = []
        for a in ((d.get("artists") or {}).get("items")) or []:
            if isinstance(a, dict):
                name = ((a.get("profile") or {}).get("name")) or ""
                if name:
                    arts.append(name)
        out.append(
            {
                "id": m.group(1),
                "name": (d.get("name") or "").strip(),
                "artists": arts,
            }
        )
    return out


def resolve_spotify_track_url(title: str, artist: str = "", album: str = "") -> str:
    """Map title/artist → open.spotify.com/track/… via Pathfinder (no API key).

    Do **not** call api.spotify.com/v1/search with the anonymous web-player
    token — Spotify rate-bans that bucket for ~22h after a few requests.
    """
    del album  # reserved for future scoring; SMTC often lacks a reliable album.
    q = " ".join(p for p in (title, artist) if (p or "").strip()).strip()
    if not q:
        return ""
    token = _spotify_web_token()
    if not token:
        return ""
    hashes = [_pathfinder_search_hash()]
    if hashes[0] != _SEARCH_HASH_FALLBACK:
        hashes.append(_SEARCH_HASH_FALLBACK)
    items: list[dict] = []
    for h in hashes:
        try:
            items = _pathfinder_search_tracks(token, q, hash_value=h)
        except Exception as exc:
            log.debug("pathfinder search failed (hash=%s…): %s", h[:12], exc)
            items = []
        if items:
            break
    if not items:
        return ""
    title_cf = (title or "").casefold()
    artist_cf = (artist or "").casefold()
    best = ""
    for item in items:
        tid = item.get("id") or ""
        if len(tid) != 22:
            continue
        name = (item.get("name") or "").casefold()
        arts = " ".join(item.get("artists") or []).casefold()
        url = f"https://open.spotify.com/track/{tid}"
        if title_cf and title_cf in name and (not artist_cf or artist_cf in arts):
            return url
        if not best:
            best = url
    return best


_resolve_cache: dict[str, tuple[float, str]] = {}
_RESOLVE_TTL = 180.0
_smtc_lock = threading.Lock()
_smtc_cache: tuple[float, dict | None] = (0.0, None)
_SMTC_TTL = 1.2  # coalesce rapid pollers


def _smtc_meta_cached() -> dict | None:
    global _smtc_cache
    now = time.time()
    with _smtc_lock:
        if _smtc_cache[1] is not None and now - _smtc_cache[0] < _SMTC_TTL:
            return _smtc_cache[1]
    meta = _run_smtc_powershell()
    with _smtc_lock:
        _smtc_cache = (time.time(), meta)
    return meta


def _url_from_uri_hint(uri: str) -> str:
    uri = (uri or "").strip()
    if not uri:
        return ""
    m = _TRACK_URI_RE.search(uri) or _TRACK_URL_RE.search(uri)
    if m:
        return f"https://open.spotify.com/track/{m.group(1)}"
    return ""


def read_spotify_now_playing() -> dict | None:
    """Return {url,title,artist,cover} for the Spotify SMTC session, or None."""
    if not is_windows():
        return None
    meta = _smtc_meta_cached()
    if not meta or not meta.get("playing"):
        return None
    title = (meta.get("title") or "").strip()
    artist = (meta.get("artist") or "").strip()
    album = (meta.get("album") or "").strip()
    if not title:
        return None
    track_url = _url_from_uri_hint(str(meta.get("uri") or ""))
    if not track_url:
        key = f"{title}|{artist}|{album}".casefold()
        now = time.time()
        cached = _resolve_cache.get(key)
        if cached and now - cached[0] < _RESOLVE_TTL and cached[1]:
            track_url = cached[1]
        else:
            track_url = resolve_spotify_track_url(title, artist, album)
            if track_url:
                _resolve_cache[key] = (now, track_url)
            elif cached and cached[1]:
                # Keep last good URL briefly while search flakes.
                track_url = cached[1]
    if not track_url:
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


_refresh_lock = threading.Lock()
_refresh_inflight = False


def refresh_nowplaying_async(path: str) -> None:
    """Single-flight background bridge writer — polls must not stampede PowerShell."""
    global _refresh_inflight
    with _refresh_lock:
        if _refresh_inflight:
            return
        _refresh_inflight = True

    def _run() -> None:
        global _refresh_inflight
        try:
            write_nowplaying_file(path)
        finally:
            with _refresh_lock:
                _refresh_inflight = False

    threading.Thread(target=_run, daemon=True).start()
