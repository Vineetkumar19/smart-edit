#!/usr/bin/env bash
# One-time setup for Mac and Linux. Usage:  ./install.sh   (or ./install.sh --cpu)
cd "$(dirname "$0")" || exit 1
PY=""
for candidate in python3.12 python3.13 python3.11 python3.10 python3 python; do
  if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
    PY="$candidate"; break
  fi
done
if [ -z "$PY" ]; then
  echo
  echo "  Python 3.10 or newer was not found. Install it, then run ./install.sh again:"
  echo "    Mac:            brew install python@3.12      (or https://www.python.org/downloads/)"
  echo "    Ubuntu/Debian:  sudo apt install python3 python3-venv"
  echo
  exit 1
fi
exec "$PY" install.py "$@"
