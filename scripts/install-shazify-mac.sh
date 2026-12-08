#!/bin/bash
# Install Shazify as a double-clickable macOS app with helpers + first-run permissions.
# Usage:  bash scripts/install-shazify-mac.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APP_DIR="${SHAZIFY_INSTALL_DIR:-$HOME/Applications}/Shazify.app"
SUPPORT="$HOME/Library/Application Support/Shazify"
LAUNCH_AGENTS="$HOME/Library/LaunchAgents"
AGENT_PLIST="$LAUNCH_AGENTS/local.shazify.nowplaying.plist"
PY="$ROOT/.venv/bin/python"

say() { printf '→ %s\n' "$*"; }
fail() { printf '✗ %s\n' "$*" >&2; exit 1; }

[[ "$(uname -s)" == Darwin ]] || fail "this installer is for macOS only"
[[ -x "$PY" ]] || fail "missing venv python at $PY — create .venv first"
[[ -f "$ROOT/Spotify_Downloader.py" ]] || fail "Spotify_Downloader.py not found in $ROOT"

say "preparing Application Support helpers"
mkdir -p "$SUPPORT" "$HOME/Applications" "$LAUNCH_AGENTS"
chmod +x "$ROOT/scripts/"*.sh 2>/dev/null || true
cp -f "$ROOT/scripts/write-now-playing.sh" "$SUPPORT/write-now-playing.sh"
cp -f "$ROOT/scripts/download-now-playing.sh" "$SUPPORT/download-now-playing.sh" 2>/dev/null || true
chmod +x "$SUPPORT/write-now-playing.sh"

# Brand assets — copy the real logo files (never redraw over them).
mkdir -p "$SUPPORT"
for f in shazify-mark.png shazify-logo-white.png shazify-menubar.png shazify-logo-source.png; do
  if [[ -f "$ROOT/assets/$f" ]]; then
    cp -f "$ROOT/assets/$f" "$SUPPORT/$f"
  fi
done
if [[ -f "$SUPPORT/shazify-menubar.png" ]]; then
  cp -f "$SUPPORT/shazify-menubar.png" "$SUPPORT/menubarTemplate22.png"
fi

say "writing Shazify.app to $APP_DIR"
rm -rf "$APP_DIR"
mkdir -p "$APP_DIR/Contents/MacOS" "$APP_DIR/Contents/Resources"

# App icon (icns if present)
if [[ -f "$ROOT/app.icns" ]]; then
  cp -f "$ROOT/app.icns" "$APP_DIR/Contents/Resources/AppIcon.icns"
fi
if [[ -f "$SUPPORT/shazify-mark.png" ]]; then
  cp -f "$SUPPORT/shazify-mark.png" "$APP_DIR/Contents/Resources/shazify-mark.png"
fi

cat >"$APP_DIR/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>Shazify</string>
  <key>CFBundleDisplayName</key><string>Shazify</string>
  <key>CFBundleIdentifier</key><string>local.shazify.spotify-downloader</string>
  <key>CFBundleVersion</key><string>2.9.0</string>
  <key>CFBundleShortVersionString</key><string>2.9.0</string>
  <key>CFBundleExecutable</key><string>Shazify</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSSupportsAutomaticGraphicsSwitching</key><true/>
  <key>NSAppleEventsUsageDescription</key>
  <string>Shazify reads the track playing in Spotify so you can queue and download it without copying links.</string>
  <key>NSAppleMusicUsageDescription</key>
  <string>Shazify needs access to control and read Spotify playback for now-playing capture.</string>
</dict>
</plist>
PLIST

# Launcher: detach python (Tahoe trampoline bug) + keep single-instance + nowplaying bridge.
cat >"$APP_DIR/Contents/MacOS/Shazify" <<LAUNCH
#!/bin/bash
ROOT=$(printf '%q' "$ROOT")
PY=$(printf '%q' "$PY")
SUPPORT="\$HOME/Library/Application Support/Shazify"
export PATH="/opt/homebrew/bin:/usr/local/bin:\$PATH"
mkdir -p "\$SUPPORT"
cd "\$ROOT" || exit 1

# Second click → ask the live instance to show (single-instance).
EXISTING="\$(pgrep -f "\$ROOT/Spotify_Downloader.py" | head -1 || true)"
if [[ -n "\${EXISTING:-}" ]]; then
  TMP="\$(mktemp "\$SUPPORT/inbox.XXXXXX")"
  printf '%s\\n' '{"action":"show"}' >"\$TMP"
  mv -f "\$TMP" "\$SUPPORT/inbox.url"
  exit 0
fi

# Ensure Spotify now-playing bridge is running (Automation belongs to bash/osascript).
NP_SCRIPT="\$SUPPORT/write-now-playing.sh"
[[ -x "\$NP_SCRIPT" ]] || NP_SCRIPT="\$ROOT/scripts/write-now-playing.sh"
NP_PID_FILE="\$SUPPORT/nowplaying-daemon.pid"
NP_LOOP="\$SUPPORT/nowplaying-daemon.sh"
if [[ -x "\$NP_SCRIPT" ]]; then
  if [[ -f "\$NP_PID_FILE" ]]; then
    OLD="\$(cat "\$NP_PID_FILE" 2>/dev/null || true)"
    if [[ -n "\${OLD:-}" ]] && ! kill -0 "\$OLD" 2>/dev/null; then
      rm -f "\$NP_PID_FILE"
    fi
  fi
  if [[ ! -f "\$NP_PID_FILE" ]]; then
    cat >"\$NP_LOOP" <<EOF
#!/bin/bash
while true; do
  /bin/bash \$(printf '%q' "\$NP_SCRIPT") >/dev/null 2>&1 || true
  sleep 1
done
EOF
    chmod +x "\$NP_LOOP"
    /bin/bash "\$NP_LOOP" &
    echo \$! >"\$NP_PID_FILE"
  fi
fi

export SHAZIFY_DETACHED=1
# First-run wizard inside the app asks for Automation / Accessibility.
/usr/bin/env SHAZIFY_DETACHED=1 SHAZIFY_SHOW="\${SHAZIFY_SHOW:-}" \$PY "\$ROOT/Spotify_Downloader.py" &
disown
exit 0
LAUNCH
chmod +x "$APP_DIR/Contents/MacOS/Shazify"

# LaunchAgent keeps the Spotify bridge alive across logins (optional but stable).
cat >"$AGENT_PLIST" <<AGENT
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>local.shazify.nowplaying</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string>$SUPPORT/write-now-playing.sh</string>
  </array>
  <key>StartInterval</key><integer>2</integer>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>$SUPPORT/nowplaying-agent.log</string>
  <key>StandardErrorPath</key><string>$SUPPORT/nowplaying-agent.log</string>
</dict>
</plist>
AGENT
launchctl bootout "gui/$(id -u)/local.shazify.nowplaying" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$AGENT_PLIST" 2>/dev/null || launchctl load "$AGENT_PLIST" 2>/dev/null || true

# Clear first-run flag so the next launch shows the permissions wizard.
"$PY" - <<'PY' || true
import json, os
path = os.path.expanduser("~/Library/Application Support/Shazify/config.json")
data = {}
if os.path.isfile(path):
    try:
        data = json.load(open(path, encoding="utf-8"))
    except Exception:
        data = {}
data["setup_completed"] = False
data["hotkey_accessibility_nudge_shown"] = False
os.makedirs(os.path.dirname(path), exist_ok=True)
json.dump(data, open(path, "w", encoding="utf-8"), indent=2)
print("setup flag reset")
PY

# Hotkey Quick Action (optional)
if [[ -x "$ROOT/scripts/install-hotkey-service.sh" ]]; then
  say "installing ⌘⇧D Quick Action"
  bash "$ROOT/scripts/install-hotkey-service.sh" || true
fi

# FFmpeg hint
if ! command -v ffmpeg >/dev/null 2>&1; then
  say "FFmpeg not on PATH — install with: brew install ffmpeg"
fi

# Drop a Finder alias-friendly open
xattr -dr com.apple.quarantine "$APP_DIR" 2>/dev/null || true

say "installed: $APP_DIR"
say "opening Shazify (permissions wizard on first run)…"
open "$APP_DIR"
printf '\nNext steps if prompted:\n'
printf '  1) Automation → allow Terminal/osascript (or Shazify) to control Spotify\n'
printf '  2) Accessibility → enable Python / Shazify for ⌘⇧D\n'
printf '  3) Keep FFmpeg installed (brew install ffmpeg)\n'
