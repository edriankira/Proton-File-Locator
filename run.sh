#!/usr/bin/env bash
# Launch Proton File Locator using the project's virtual environment.
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec "$DIR/.venv/bin/python" "$DIR/main.py" "$@"
