#!/bin/bash
# Add the Spotify track currently on the player to Shazify's download list.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON="$ROOT/.venv/bin/python"
APP="$ROOT/Spotify_Downloader.py"
# Must match Spotify_Downloader._config_dir() on macOS
INBOX_DIR="${HOME}/Library/Application Support/Shazify"
LOG_DIR="${HOME}/.config/shazify"
INBOX_FILE="$INBOX_DIR/inbox.url"
LOG_FILE="$LOG_DIR/now-playing.log"
mkdir -p "$INBOX_DIR" "$LOG_DIR"

notify() {
  local subtitle="$1"
  local message="$2"
  /usr/bin/osascript -e \
    "display notification \"${message//\"/\\\"}\" with title \"Shazify\" subtitle \"${subtitle//\"/\\\"}\"" \
    >/dev/null 2>&1 || true
}

json_escape() {
  /usr/bin/python3 -c 'import json,sys; print(json.dumps(sys.stdin.read()[:-1]))' <<<"$1"
}

if [[ ! -x "$PYTHON" ]]; then
  notify "Setup needed" "Shazify venv missing — open the app once first"
  exit 1
fi

if ! pgrep -xq Spotify; then
  notify "Spotify" "Spotify is not running"
  exit 1
fi

OSASCRIPT_ERR="$(mktemp)"
URI="$(/usr/bin/osascript -e 'tell application "Spotify" to get id of current track' 2>"$OSASCRIPT_ERR" || true)"
NAME="$(/usr/bin/osascript -e 'tell application "Spotify" to get name of current track' 2>/dev/null || true)"
ARTIST="$(/usr/bin/osascript -e 'tell application "Spotify" to get artist of current track' 2>/dev/null || true)"
if [[ -z "$URI" ]]; then
  {
    echo "---- $(date '+%Y-%m-%d %H:%M:%S') ----"
    echo "error: could not read Spotify current track"
    if [[ -s "$OSASCRIPT_ERR" ]]; then
      echo "osascript: $(tr '\n' ' ' <"$OSASCRIPT_ERR")"
    fi
  } >>"$LOG_FILE"
  rm -f "$OSASCRIPT_ERR"
  notify "Spotify blocked" "Allow Automation for Shazify/Terminal → Spotify, then retry ⌘⇧D"
  exit 1
fi
rm -f "$OSASCRIPT_ERR"

case "$URI" in
  spotify:track:*)
    ID="${URI#spotify:track:}"
    URL="https://open.spotify.com/track/${ID}"
    ;;
  *)
    notify "Unsupported" "Only Spotify tracks can be sent to Shazify"
    exit 1
    ;;
esac

LABEL="${NAME:-Track}"
if [[ -n "${ARTIST:-}" ]]; then
  LABEL="${NAME} — ${ARTIST}"
fi

{
  echo "---- $(date '+%Y-%m-%d %H:%M:%S') ----"
  echo "track: $LABEL"
  echo "url:   $URL"
  echo "mode:  gui-list"
} >>"$LOG_FILE"

URL_JSON="$(json_escape "$URL")"
TITLE_JSON="$(json_escape "${NAME:-}")"
ARTIST_JSON="$(json_escape "${ARTIST:-}")"
PAYLOAD="{\"url\": ${URL_JSON}, \"title\": ${TITLE_JSON}, \"artist\": ${ARTIST_JSON}}"

TMP_FILE="$(mktemp "$INBOX_DIR/inbox.XXXXXX")"
printf '%s\n' "$PAYLOAD" >"$TMP_FILE"
mv -f "$TMP_FILE" "$INBOX_FILE"

if ! pgrep -f "Spotify_Downloader.py" >/dev/null 2>&1; then
  open -a Shazify 2>/dev/null || {
    cd "$ROOT"
    nohup "$PYTHON" "$APP" >/dev/null 2>&1 &
    sleep 1.2
  }
fi

PID="$(pgrep -f "Spotify_Downloader.py" | head -1 || true)"
if [[ -n "${PID:-}" ]]; then
  /usr/bin/osascript >/dev/null 2>&1 <<EOF || true
tell application "System Events"
  set frontmost of first process whose unix id is $PID to true
end tell
EOF
fi

notify "Added to list" "$LABEL"
exit 0
