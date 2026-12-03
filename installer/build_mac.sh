#!/bin/bash
# Builds Steady.app for macOS (Apple Silicon by default; ARCH=x86_64 for Intel Macs), self-contained:
# a private Python 3.12 (python-build-standalone), every package as macOS wheels, FFmpeg and the AI models.
#
#   ARCH=arm64  installer/build_mac.sh ~/steady-mac      -> dist/Steady-macOS-AppleSilicon.zip
#   ARCH=x86_64 installer/build_mac.sh ~/steady-mac      -> dist/Steady-macOS-Intel.zip
# Runs on Linux or macOS. The app is NOT code-signed or notarized (that needs a paid Apple Developer ID), so the
# first launch needs one approval - see "Install Steady.command" and the README.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="$(dirname "$HERE")"
ARCH="${ARCH:-arm64}"
WORK="${1:-$HOME/steady-mac}/$ARCH"
mkdir -p "$WORK" && cd "$WORK"
if [ "$ARCH" = "arm64" ]; then
  TRIPLE=aarch64-apple-darwin; PLAT=macosx_11_0_arm64; NAME=AppleSilicon
else
  TRIPLE=x86_64-apple-darwin; PLAT=macosx_10_15_x86_64; NAME=Intel
fi
PBS="https://github.com/astral-sh/python-build-standalone/releases/download/20241016/cpython-3.12.7%2B20241016-$TRIPLE-install_only.tar.gz"
[ -f py.tar.gz ] || curl -sSL -o py.tar.gz "$PBS"

if [ ! -d wheels ]; then
  # pip picks the newest wheel that is tagged for this macOS / CPU (or older, compatible tags)
  python3 -m pip download --dest wheels --platform "$PLAT" --platform macosx_12_0_${ARCH/x86_64/x86_64} \
    --platform macosx_13_0_${ARCH} --platform macosx_14_0_${ARCH} --platform macosx_11_0_universal2 \
    --platform macosx_10_9_universal2 --platform macosx_10_9_x86_64 --platform macosx_10_15_universal2 \
    --python-version 3.12 --implementation cp --abi cp312 --only-binary=:all: \
    opencv-contrib-python numpy scipy pyyaml PySide6-Essentials imageio-ffmpeg onnxruntime faster-whisper sounddevice
fi
ls wheels/sounddevice-*.whl >/dev/null 2>&1 || python3 -m pip download --dest wheels --platform "$PLAT" \
  --platform macosx_10_9_universal2 --platform macosx_11_0_universal2 --platform macosx_10_9_x86_64 \
  --python-version 3.12 --implementation cp --abi cp312 --only-binary=:all: sounddevice

APP="build/Steady.app"
rm -rf build && mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
R="$APP/Contents/Resources"
tar xzf py.tar.gz -C "$R" && mv "$R/python" "$R/runtime"
SP="$R/runtime/lib/python3.12/site-packages"
python3 -m pip install --no-deps --no-index --target "$SP" --platform "$PLAT" --platform macosx_11_0_universal2 \
  --platform macosx_10_9_universal2 --platform macosx_10_9_x86_64 --platform macosx_12_0_${ARCH} \
  --platform macosx_13_0_${ARCH} --platform macosx_14_0_${ARCH} --platform macosx_10_15_universal2 \
  --python-version 3.12 --implementation cp --abi cp312 --only-binary=:all: wheels/*.whl -q
# trim
rm -rf "$R/runtime/include" "$R/runtime/lib/python3.12/test" "$R/runtime/lib/python3.12/idlelib" \
       "$R/runtime/lib/python3.12/tkinter" "$R/runtime/lib/python3.12/turtledemo" "$SP"/sympy "$SP"/mpmath
Q="$SP/PySide6"
rm -rf "$Q"/Qt/qml "$Q"/Qt/translations "$Q"/examples "$Q"/scripts "$Q"/include "$Q"/typesystems "$Q"/glue \
       "$Q"/Qt/lib/QtQuick*.framework "$Q"/Qt/lib/QtQml*.framework "$Q"/Qt/lib/QtPdf*.framework \
       "$Q"/Qt/lib/QtDesigner*.framework "$Q"/*.app "$Q"/Designer.app "$Q"/Linguist.app "$Q"/Assistant.app \
       "$Q"/Qt/lib/QtLabs*.framework "$Q"/Qt/lib/QtHelp.framework "$Q"/Qt/lib/QtTest.framework \
       "$Q"/Qt/lib/QtUiTools.framework "$Q"/Qt/lib/QtLottie*.framework "$Q"/Qt/lib/QtSql.framework
rm -rf "$Q"/qmlls "$Q"/qmlformat "$Q"/qmllint "$Q"/lrelease "$Q"/lupdate "$Q"/svgtoqml "$Q"/doc "$Q"/Qt/metatypes \
       "$Q"/QtQuick* "$Q"/QtQml* "$Q"/QtDesigner* "$Q"/QtHelp* "$Q"/QtTest* "$Q"/QtUiTools* "$Q"/QtLabs* "$Q"/QtSql* \
       "$Q"/libpyside6qml* "$Q"/Qt/plugins/sqldrivers
find "$SP" -name "__pycache__" -type d -prune -exec rm -rf {} +
# the wheels are universal (Intel + Apple Silicon); keep only this Mac's half of every binary, like lipo -thin
python3 "$HERE/thin_macho.py" "$R" "$ARCH"

# the app itself
mkdir -p "$R/app/tools"
cp "$SRC/run.py" "$SRC/cli.py" "$SRC/README.md" "$R/app/"
python3 - "$SRC" "$R/app" <<'PY'
import shutil, sys, os
src, dst = sys.argv[1], sys.argv[2]
ign = shutil.ignore_patterns("__pycache__", "*.pyc")
shutil.copytree(os.path.join(src, "steady"), os.path.join(dst, "steady"), ignore=ign, dirs_exist_ok=True)
def ign2(d, names):
    out = set(ign(d, names))
    if d.replace("\\", "/").endswith("assets/models"):
        out |= {"sam", "lama"}
    return out
shutil.copytree(os.path.join(src, "assets"), os.path.join(dst, "assets"), ignore=ign2, dirs_exist_ok=True)
PY
cp "$SRC/tools/selftest.py" "$SRC/tools/post.py" "$SRC/tools/make_demo.py" "$R/app/tools/"
# models: reuse the Windows payload's copies if present, else download
MOD="${MODELS:-$HOME/steady-build/models}"
mkdir -p "$R/app/assets/models/sam" "$R/app/assets/models/lama"
for f in vit_b-encoder-quant.onnx vit_b-decoder-quant.onnx; do
  if [ -f "$MOD/sam/$f" ]; then cp "$MOD/sam/$f" "$R/app/assets/models/sam/"; else
    curl -sSL -o "$R/app/assets/models/sam/$f" "https://github.com/danielgatis/rembg/releases/download/v0.0.0/$f"; fi
done
[ -f "$MOD/lama/lama_fp32.onnx" ] || { mkdir -p "$MOD/lama"; curl -sSL -o "$MOD/lama/lama_fp32.onnx" \
    "https://github.com/sounak1125/RefBoard/releases/download/inpaint-model-v1/lama_fp32.onnx"; }
# LaMa with float16-stored weights (compute stays float32): half the size, same result
python3 -c "import onnx" 2>/dev/null || python3 -m pip install -q onnx
python3 "$HERE/pack_lama.py" "$MOD/lama/lama_fp32.onnx" "$R/app/assets/models/lama/lama_fp32.onnx"

# launcher + Info.plist + icon
cat > "$APP/Contents/MacOS/Steady" <<'SH'
#!/bin/bash
# Steady launcher: the bundled Python runs the app; nothing outside the bundle is used.
DIR="$(cd "$(dirname "$0")/../Resources" && pwd)"
export PYTHONDONTWRITEBYTECODE=1
exec "$DIR/runtime/bin/python3" "$DIR/app/run.py" "$@"
SH
chmod +x "$APP/Contents/MacOS/Steady"
cat > "$APP/Contents/Info.plist" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Steady</string>
  <key>CFBundleDisplayName</key><string>Steady</string>
  <key>CFBundleIdentifier</key><string>app.steady.editor</string>
  <key>CFBundleVersion</key><string>1.0.0</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>CFBundleExecutable</key><string>Steady</string>
  <key>CFBundleIconFile</key><string>Steady</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>LSMinimumSystemVersion</key><string>11.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSRequiresAquaSystemAppearance</key><false/>
  <key>LSApplicationCategoryType</key><string>public.app-category.video</string>
  <key>CFBundleDocumentTypes</key><array><dict>
    <key>CFBundleTypeName</key><string>Video or photo</string>
    <key>CFBundleTypeRole</key><string>Editor</string>
    <key>LSItemContentTypes</key><array><string>public.movie</string><string>public.image</string></array>
  </dict></array>
</dict></plist>
PL
python3 - "$SRC/assets/steady.png" "$R/Steady.icns" <<'PY'
import sys
from PIL import Image
im = Image.open(sys.argv[1]).convert("RGBA")
im.save(sys.argv[2], format="ICNS", sizes=[(16, 16), (32, 32), (64, 64), (128, 128), (256, 256), (512, 512)])
PY

# a helper for the first launch (unsigned app): copies to /Applications and clears the download quarantine
cat > "build/Install Steady.command" <<'SH'
#!/bin/bash
# Installs Steady.app into /Applications and lets macOS open it (the app is not notarized by Apple).
cd "$(dirname "$0")"
echo "Installing Steady into /Applications ..."
rm -rf "/Applications/Steady.app"
cp -R "Steady.app" "/Applications/" && xattr -dr com.apple.quarantine "/Applications/Steady.app" 2>/dev/null
echo "Done. Opening Steady ..."
open "/Applications/Steady.app"
SH
chmod +x "build/Install Steady.command"
cat > "build/READ ME FIRST.txt" <<'TXT'
STEADY for macOS (public beta) - free, works offline.

1. Double-click "Install Steady.command".
   macOS may say it cannot verify the developer: right-click it, choose Open, then Open again.
2. Steady is copied to Applications and opens. From then on, open it like any app.

Everything Steady needs is inside the app - nothing is downloaded. Apple Silicon build: M1 or newer.
TXT
mkdir -p "$SRC/dist"
OUT="$SRC/dist/Steady-macOS-$NAME.zip"
rm -f "$OUT"
(cd build && zip -qry "$OUT" "Steady.app" "Install Steady.command" "READ ME FIRST.txt")
du -sh "$APP" "$OUT"
