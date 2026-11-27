#!/usr/bin/env bash
# Reproducible Windows x64 installer build on Linux (no Windows machine needed).
# Needs: rustup target x86_64-pc-windows-gnu, mingw-w64, nsis, node/npm, python venv with pip.
# Sources: CPython 3.12 (NuGet 'python'), win_amd64 wheels (PyPI), FFmpeg/FFprobe (npm @ffmpeg-installer / @ffprobe-installer).
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd); W=${WORK:-/tmp/akgs-win}; S=$W/stage; OUT=${OUT:-$ROOT/dist}
mkdir -p "$W" "$S/runtime/python" "$S/runtime/ffmpeg" "$OUT"
PYV=3.12.10
curl -sfL -o "$W/python.nupkg" "https://api.nuget.org/v3-flatcontainer/python/$PYV/python.$PYV.nupkg"
(cd "$W" && rm -rf pynuget && mkdir pynuget && cd pynuget && unzip -q ../python.nupkg) && cp -r "$W/pynuget/tools/." "$S/runtime/python/"
SP="$S/runtime/python/Lib/site-packages"; mkdir -p "$SP"
pip install -q --platform win_amd64 --python-version 3.12 --implementation cp --only-binary=:all: --target "$SP" -r "$ROOT/backend/requirements.txt" pywin32-ctypes
(cd "$ROOT/frontend" && npm ci && npm run build)
(cd "$ROOT/backend" && tar cf - --exclude=__pycache__ akgs) | tar xf - -C "$SP"
mkdir -p "$SP/akgs/static" && cp -r "$ROOT/frontend/dist/." "$SP/akgs/static/"
(cd "$W" && npm pack @ffmpeg-installer/win32-x64@4.1.0 @ffprobe-installer/win32-x64@5.1.0 >/dev/null && for f in *.tgz; do mkdir -p "${f%.tgz}" && tar xzf "$f" -C "${f%.tgz}"; done)
cp "$W"/ffmpeg-installer-win32-x64-*/package/ffmpeg.exe "$W"/ffprobe-installer-win32-x64-*/package/ffprobe.exe "$S/runtime/ffmpeg/"
(cd "$ROOT/desktop/src-tauri" && TAURI_CONFIG='{"bundle":{"externalBin":[]}}' cargo build --release --target x86_64-pc-windows-gnu)
R="$ROOT/desktop/src-tauri/target/x86_64-pc-windows-gnu/release"
cp "$R/ak-growth-studio.exe" "$S/AK Growth Studio.exe"; cp "$R/WebView2Loader.dll" "$S/"; cp "$ROOT/desktop/src-tauri/icons/icon.ico" "$S/app.ico"
cp "$ROOT/desktop/windows/LICENSE.txt" "$S/LICENSE.txt"
makensis -V2 -DSTAGE="$S" -DOUTFILE="$OUT/AK-Growth-Studio-Windows-x64-Setup.exe" "$ROOT/desktop/windows/installer.nsi"
echo "built $OUT/AK-Growth-Studio-Windows-x64-Setup.exe"
