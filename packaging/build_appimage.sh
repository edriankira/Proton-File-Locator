#!/usr/bin/env bash
# Build dist/Proton_File_Locator-x86_64.AppImage.
# Requires the project venv (./install.sh) and appimagetool, either on PATH or at
# build/appimage/appimagetool-x86_64.AppImage (https://github.com/AppImage/appimagetool/releases).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="$ROOT/.venv/bin/python"
BUILD="$ROOT/build/appimage"
APPDIR="$BUILD/AppDir"
OUT="$ROOT/dist/Proton_File_Locator-x86_64.AppImage"
TOOL="${APPIMAGETOOL:-$BUILD/appimagetool-x86_64.AppImage}"
[ -x "$TOOL" ] || TOOL="$(command -v appimagetool || true)"

"$PY" -m pip install -q pyinstaller

echo "==> PyInstaller bundle"
"$PY" -m PyInstaller --noconfirm --clean --log-level WARN \
    --distpath "$BUILD/pyinstaller" --workpath "$BUILD/work" \
    "$ROOT/packaging/proton-file-locator.spec"

echo "==> AppDir"
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/lib"
cp -a "$BUILD/pyinstaller/proton-file-locator" "$APPDIR/usr/lib/"
install -m 755 "$ROOT/packaging/AppRun" "$APPDIR/AppRun"
cp "$ROOT/packaging/proton-file-locator.desktop" "$APPDIR/"
"$PY" "$ROOT/packaging/render_icon.py" "$ROOT/assets/icons/proton-file-locator.svg" "$APPDIR/proton-file-locator.png"
ln -sf proton-file-locator.png "$APPDIR/.DirIcon"

if [ -z "$TOOL" ]; then
    echo "appimagetool not found. Download appimagetool-x86_64.AppImage from"
    echo "https://github.com/AppImage/appimagetool/releases into $BUILD/ and rerun." >&2
    exit 1
fi

echo "==> AppImage"
mkdir -p "$ROOT/dist"
# Extract-and-run so the build also works without FUSE (containers, Flatpak sandboxes).
# Build to a temp file, then rename over the old one: a running copy keeps its
# (now unlinked) file, so rebuilding works while the app is open.
rm -f "$OUT.tmp"
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$TOOL" --no-appstream "$APPDIR" "$OUT.tmp"
mv -f "$OUT.tmp" "$OUT"
echo "Built $OUT ($(du -h "$OUT" | cut -f1))"
