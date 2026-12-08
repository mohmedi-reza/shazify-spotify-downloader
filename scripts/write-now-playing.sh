#!/bin/bash
# Write Spotify's current track for Shazify to read (avoids Python.app Automation).
set -euo pipefail

OUT_DIR="${HOME}/Library/Application Support/Shazify"
OUT_FILE="$OUT_DIR/nowplaying.json"
mkdir -p "$OUT_DIR"

write_json() {
  /usr/bin/python3 -c 'import json,sys; open(sys.argv[1],"w",encoding="utf-8").write(json.dumps(json.loads(sys.argv[2]),ensure_ascii=False)+"\n")' "$OUT_FILE" "$1"
}

if ! pgrep -xq Spotify; then
  write_json '{"playing":false}'
  exit 0
fi

ERR="$(mktemp)"
RAW="$(
  /usr/bin/osascript 2>"$ERR" <<'APPLESCRIPT' || true
tell application "Spotify"
  if not running then return ""
  try
    set tid to id of current track
    set tname to name of current track
    set tartist to artist of current track
    set tart to artwork url of current track
    return tid & "|||" & tname & "|||" & tartist & "|||" & tart
  on error errMsg
    return "ERR|||" & errMsg
  end try
end tell
APPLESCRIPT
)"
RAW="$(printf '%s' "$RAW" | tr -d '\r')"
ERR_TXT="$(tr '\n' ' ' <"$ERR" 2>/dev/null || true)"
rm -f "$ERR"

/usr/bin/python3 - "$OUT_FILE" "$RAW" "$ERR_TXT" <<'PY'
import json, sys

out, raw, err = sys.argv[1], sys.argv[2], sys.argv[3]

def dump(payload: dict) -> None:
    with open(out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
        f.write("\n")

def denied(text: str) -> bool:
    low = (text or "").lower()
    return "not authorized" in low or "not allowed" in low or "1743" in (text or "")

if not raw:
    payload = {"playing": False}
    if denied(err):
        payload["error"] = "automation_denied"
    dump(payload)
    raise SystemExit(0)

if raw.startswith("ERR|||"):
    msg = raw.split("|||", 1)[-1]
    payload = {"playing": False}
    if denied(msg):
        payload["error"] = "automation_denied"
    dump(payload)
    raise SystemExit(0)

parts = raw.split("|||")
if len(parts) < 3:
    dump({"playing": False})
    raise SystemExit(0)

uri, name, artist = parts[0].strip(), parts[1].strip(), parts[2].strip()
cover = parts[3].strip() if len(parts) > 3 else ""
if not uri.startswith("spotify:track:"):
    dump({"playing": False})
    raise SystemExit(0)

track_id = uri.split(":")[-1]
dump(
    {
        "playing": True,
        "url": f"https://open.spotify.com/track/{track_id}",
        "title": name,
        "artist": artist,
        "cover": cover,
    }
)
PY
