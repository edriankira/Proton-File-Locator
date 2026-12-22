#!/usr/bin/env bash
# Install Proton File Locator for the current user (no root required).
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

PY="${PYTHON:-python3}"
"$PY" - <<'PYCHECK'
import sys
if sys.version_info < (3, 11):
    sys.exit(f"Python 3.11+ is required, found {sys.version.split()[0]}")
PYCHECK

# A system update can move Python to a new minor version (e.g. 3.13 -> 3.14). The venv's
# interpreter then still runs but no longer sees its packages, so rebuild it.
if ! "$DIR/.venv/bin/python" -m pip --version >/dev/null 2>&1; then
    echo "Creating virtual environment in $DIR/.venv"
    "$PY" -m venv --clear "$DIR/.venv"
fi
"$DIR/.venv/bin/python" -m pip install --upgrade pip >/dev/null
"$DIR/.venv/bin/python" -m pip install -r "$DIR/requirements.txt"
chmod +x "$DIR/run.sh"

APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$APPS"
cat > "$APPS/proton-file-locator.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Proton File Locator
Comment=Find, link and back up Proton game saves
Exec="$DIR/run.sh"
Icon=$DIR/assets/icons/proton-file-locator.svg
Terminal=false
Categories=Utility;Game;
StartupWMClass=proton-file-locator
DESKTOP
update-desktop-database "$APPS" >/dev/null 2>&1 || true
echo "Installed. Launch 'Proton File Locator' from the application menu, or run: $DIR/run.sh"
