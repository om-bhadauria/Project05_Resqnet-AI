#!/usr/bin/env bash
# Vendors the renderer-only globe build into the Flutter Android asset bundle.
# Run from apps/citizen-mobile AFTER `npm run build:globe` in apps/main-web:
#   bash tool/sync_globe_assets.sh
# The destination is generated output; this script is the only supported way
# to refresh it, so the APK always ships the reviewed bundle.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
SOURCE="$APP_DIR/../main-web/dist-globe"
DEST="$APP_DIR/assets/globe"

if [[ ! -f "$SOURCE/index.html" ]]; then
  echo "Globe build not found at $SOURCE" >&2
  echo "Run 'npm run build:globe' in apps/main-web first." >&2
  exit 1
fi

case "$DEST" in
  */assets/globe) ;;
  *)
    echo "Refusing to sync into unexpected destination: $DEST" >&2
    exit 1
    ;;
esac

rm -rf "$DEST"
mkdir -p "$DEST"
cp -R "$SOURCE/." "$DEST/"

echo "Synced globe assets to ${DEST#$APP_DIR/}:"
find "$DEST" -type f -print0 | sort -z | while IFS= read -r -d "" file; do
  printf '%s  %s\n' "$(sha256sum "$file" | cut -d' ' -f1)" "${file#$DEST/}"
done
