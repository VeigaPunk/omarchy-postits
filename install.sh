#!/bin/sh
# install.sh [gkeep] [eureka] [eurekabutwwkd] — no names = all three.
# Checks every requirement first; changes nothing unless all of them pass.
set -eu

ROOT=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
if ! command -v python3 >/dev/null 2>&1; then
  echo "Cannot install; nothing was changed. Missing: python3 (sudo pacman -S --needed python)" >&2
  exit 1
fi
exec python3 "$ROOT/postits.py" install "$0" "$@"
