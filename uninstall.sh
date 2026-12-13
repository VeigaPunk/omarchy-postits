#!/bin/sh
# uninstall.sh [gkeep] [eureka] [eurekabutwwkd] — no names = all three.
# Removes what install.sh added. Notes in $XDG_DATA_HOME/<widget>/ are never removed.
set -eu

ROOT=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
if ! command -v python3 >/dev/null 2>&1; then
  echo "Cannot uninstall; nothing was changed. Missing: python3 (sudo pacman -S --needed python)" >&2
  exit 1
fi
exec python3 "$ROOT/postits.py" uninstall "$0" "$@"
