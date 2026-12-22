#!/bin/sh
# Runs the server without Docker. Needs Python 3.11 or later.
set -eu
cd "$(dirname "$0")"
[ -f .env ] || { echo "Run ./setup.sh first" >&2; exit 1; }
if ! cmp -s requirements.txt .venv/installed 2>/dev/null; then
  [ -d .venv ] || python3 -m venv .venv
  if [ -x .venv/bin/pip ]; then .venv/bin/pip install -q -r requirements.txt; else uv pip install -q -p .venv -r requirements.txt; fi
  cp requirements.txt .venv/installed
fi
exec .venv/bin/python -m quickreply .env
