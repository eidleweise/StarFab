#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if ! command -v uv >/dev/null 2>&1; then
    echo "Error: uv is required. Install uv, then run this script again." >&2
    exit 1
fi

uv venv --python 3.11 --allow-existing .venv
uv pip install --python .venv/bin/python -r requirements.txt
exec .venv/bin/python extract_blueprints.py "$@"
