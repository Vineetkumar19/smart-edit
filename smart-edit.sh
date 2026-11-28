#!/usr/bin/env bash
# Usage:  ./smart-edit.sh ["video.mp4" | folder] [options]     (installs itself on first run)
HERE="$(cd "$(dirname "$0")" && pwd)"
if [ ! -f "$HERE/.venv/.smart-edit-ready" ]; then
  "$HERE/install.sh" || exit 1
fi
export SMART_EDIT_HOME="$HERE"
export PYTHONPATH="$HERE${PYTHONPATH:+:$PYTHONPATH}"
exec "$HERE/.venv/bin/python" -m smart_edit "$@"
