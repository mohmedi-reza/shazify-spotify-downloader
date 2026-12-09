#!/bin/bash
# Build an Installer.app .pkg that drops Shazify.app into /Applications.
# Usage: packaging/macos/build-pkg.sh <path-to-Shazify.app> <out.pkg> <version>
set -euo pipefail

APP_SRC="${1:?usage: build-pkg.sh <Shazify.app> <out.pkg> <version>}"
OUT_PKG="${2:?}"
VERSION="${3:?}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
SCRIPTS="$(cd "$(dirname "$0")" && pwd)/scripts"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/shazify-pkg.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT

[[ -d "$APP_SRC" ]] || { echo "missing app: $APP_SRC" >&2; exit 1; }
[[ -x "$SCRIPTS/postinstall" ]] || chmod +x "$SCRIPTS/postinstall"

mkdir -p "$WORK/root/Applications"
ditto "$APP_SRC" "$WORK/root/Applications/Shazify.app"

pkgbuild \
  --root "$WORK/root" \
  --scripts "$SCRIPTS" \
  --identifier "com.mohmedi.reza.shazify" \
  --version "$VERSION" \
  --install-location "/" \
  --ownership recommended \
  "$OUT_PKG"

echo "wrote $OUT_PKG ($(du -h "$OUT_PKG" | awk '{print $1}'))"
