#!/bin/sh
# Shazify installer (macOS + Linux) - safe to pipe: curl -fsSL <raw-url> | sh
#
# Design rules (AI agents drive this):
#   - zero prompts, zero sudo, no TTY reads: everything is user-scope
#   - downloads come from GitHub release assets (SHA256-verified against the
#     release's checksums.txt before anything is installed)
#   - idempotent: re-running replaces the previous install
#
# macOS note: prefer the Homebrew cask (commands in the README); this
# script is the no-Homebrew fallback and does the same quarantine clearing.
set -eu

REPO="mohmedi-reza/shazify-spotify-downloader"
BASE="https://github.com/$REPO/releases/latest/download"
BIN_DIR="$HOME/.local/bin"
OS="$(uname -s)"
ARCH="$(uname -m)"

say() { printf '%s\n' "$*"; }
fail() { printf 'error: %s\n' "$*" >&2; exit 1; }

case "$OS" in
  Darwin)
    case "$ARCH" in
      arm64) ASSET="Shazify-macOS.pkg" ;;
      x86_64) ASSET="Shazify-macOS-Intel.pkg" ;;
      *) fail "unsupported macOS architecture: $ARCH" ;;
    esac
    SHATOOL="shasum -a 256"
    ;;
  Linux)
    case "$ARCH" in
      x86_64) ASSET="Shazify-Linux" ;;
      *) fail "unsupported Linux architecture: $ARCH (releases ship x86_64)" ;;
    esac
    SHATOOL="sha256sum"
    ;;
  *) fail "unsupported OS: $OS (use install.ps1 on Windows)" ;;
esac

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

say "downloading $ASSET (latest release)..."
curl -fsSL -o "$TMP/$ASSET" "$BASE/$ASSET"
curl -fsSL -o "$TMP/checksums.txt" "$BASE/checksums.txt"

EXPECTED="$(grep " $ASSET\$" "$TMP/checksums.txt" | awk '{print $1}')"
[ -n "$EXPECTED" ] || fail "checksums.txt has no entry for $ASSET"
ACTUAL="$($SHATOOL "$TMP/$ASSET" | awk '{print $1}')"
[ "$ACTUAL" = "$EXPECTED" ] || fail "SHA256 mismatch for $ASSET (got $ACTUAL, want $EXPECTED)"
say "checksum verified"

mkdir -p "$BIN_DIR"
if [ "$OS" = "Darwin" ]; then
  # Prefer /Applications when passwordless sudo works; otherwise expand the
  # pkg into ~/Applications (still zero-prompt / no TTY reads).
  APP_DIR="/Applications"
  if command -v sudo >/dev/null 2>&1 && sudo -n true 2>/dev/null; then
    sudo -n installer -pkg "$TMP/$ASSET" -target /
  else
    APP_DIR="$HOME/Applications"
    mkdir -p "$APP_DIR"
    rm -rf "$APP_DIR/Shazify.app" "$TMP/expanded"
    pkgutil --expand-full "$TMP/$ASSET" "$TMP/expanded"
    FOUND="$(find "$TMP/expanded" -name 'Shazify.app' -type d | head -1)"
    [ -n "$FOUND" ] || fail "pkg payload missing Shazify.app"
    ditto "$FOUND" "$APP_DIR/Shazify.app"
  fi
  # ad-hoc signed app: clearing quarantine here is what the Homebrew cask
  # does post-install, so first launch never hits the Gatekeeper dialog
  xattr -dr com.apple.quarantine "$APP_DIR/Shazify.app" 2>/dev/null || true
  ln -sf "$APP_DIR/Shazify.app/Contents/MacOS/Shazify" "$BIN_DIR/shazify"
  say "installed: $APP_DIR/Shazify.app (GUI) + $BIN_DIR/shazify (CLI)"
else
  install -m 0755 "$TMP/$ASSET" "$BIN_DIR/shazify"
  say "installed: $BIN_DIR/shazify (run with no arguments for the GUI)"
fi

case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *)
    say ""
    say "note: $BIN_DIR is not on your PATH. add this to your shell profile:"
    say "  export PATH=\"\$HOME/.local/bin:\$PATH\""
    ;;
esac

say ""
say "try: shazify --help"
