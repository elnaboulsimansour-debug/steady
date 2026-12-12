#!/bin/bash
# Builds Steady.app for macOS, self-contained like the Windows Setup: a private Python 3.12 (python-build-standalone),
# every package as macOS wheels, FFmpeg (inside imageio-ffmpeg) and the AI models - nothing is downloaded later.
#
#   ARCH=arm64  installer/build_mac.sh [work_dir]   -> dist/Steady-Mac-Apple-Silicon.dmg  (M1 and newer)
#   ARCH=x86_64 installer/build_mac.sh [work_dir]   -> dist/Steady-Mac-Intel.dmg          (older Intel Macs)
# On macOS it signs the app ad hoc (every binary must carry a signature to run on Apple Silicon) and makes a .dmg
# with hdiutil. On Linux it makes a .zip instead (for checking the build only). Not notarized: that needs a paid
# Apple Developer ID, so the first launch needs Privacy & Security > Open Anyway (see "READ ME FIRST.txt").
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="$(dirname "$HERE")"
ARCH="${ARCH:-arm64}"
WORK="${1:-$HOME/steady-mac}/$ARCH"
mkdir -p "$WORK" && cd "$WORK"
if [ "$ARCH" = "arm64" ]; then
  TRIPLE=aarch64-apple-darwin; NAME=Apple-Silicon; WHO="Macs with Apple Silicon (M1, M2, M3, M4 and newer)"
  OPENCV="opencv-contrib-python"
  PLATS="macosx_11_0_arm64 macosx_12_0_arm64 macosx_13_0_arm64 macosx_14_0_arm64 macosx_11_0_universal2 macosx_10_9_universal2 macosx_10_15_universal2"
else
  TRIPLE=x86_64-apple-darwin; NAME=Intel; WHO="Macs with an Intel processor"
  # OpenCV 5's Intel-Mac wheel has no FFmpeg inside, so it can't open videos (found by the Intel runner's self-test,
  # 2026-12-12). 4.12.0.88 is the newest Intel wheel that has it; all of Steady's tests pass with it.
  OPENCV="opencv-contrib-python==4.12.0.88"
  PLATS="macosx_10_9_x86_64 macosx_10_15_x86_64 macosx_11_0_x86_64 macosx_12_0_x86_64 macosx_13_0_x86_64 macosx_14_0_x86_64 macosx_10_9_universal2 macosx_11_0_universal2 macosx_10_15_universal2"
fi
PF=""; for p in $PLATS; do PF="$PF --platform $p"; done
PIPARGS="$PF --python-version 3.12 --implementation cp --abi cp312 --only-binary=:all:"

# the same Python as the Windows Setup
PBS="https://github.com/astral-sh/python-build-standalone/releases/download/20241016/cpython-3.12.7%2B20241016-$TRIPLE-install_only.tar.gz"
[ -f py.tar.gz ] || curl -fsSL -o py.tar.gz "$PBS"

# the same packages as the Windows Setup (onnxruntime instead of onnxruntime-directml; it brings Core ML on Macs)
if [ ! -f wheels/.done ]; then
  rm -rf "${WORK:?}/wheels"
  python3 -m pip download -q --dest wheels $PIPARGS "$OPENCV" numpy scipy pyyaml PySide6-Essentials \
    imageio-ffmpeg onnxruntime faster-whisper sounddevice
  touch wheels/.done
fi

B="${WORK:?}/build"
APP="$B/Steady.app"
rm -rf "${B:?}"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
R="$APP/Contents/Resources"
tar xzf py.tar.gz -C "$R" && mv "$R/python" "$R/runtime"
PYL="$R/runtime/lib"
SP="$PYL/python3.12/site-packages"
python3 -m pip install -q --no-deps --no-index --target "$SP" $PIPARGS wheels/*.whl
# Steady reads and writes video through OpenCV's FFmpeg: refuse to build an app whose OpenCV has none
ls "$SP/cv2/.dylibs/" | grep -q "^libavcodec" || { echo "ERROR: this OpenCV for $ARCH has no FFmpeg (videos won't open)"; exit 1; }

# trim what Steady never uses (the same list as Windows: tests, Tk, headers, Qt Quick/QML/Designer and their tools)
python3 - "$R" <<'PY'
import glob, os, shutil, sys
R = sys.argv[1]
L = os.path.join(R, "runtime", "lib")
SP = os.path.join(L, "python3.12", "site-packages")
Q = os.path.join(SP, "PySide6")
pats = [os.path.join(R, "runtime", "include")] + [os.path.join(L, "python3.12", d) for d in ("test", "idlelib", "tkinter", "turtledemo")]
pats += [os.path.join(L, p) for p in ("tcl*", "tk*", "itcl*", "thread*", "python3.12/lib-dynload/_tkinter*")]
pats += [os.path.join(SP, p) for p in ("sympy", "mpmath", "sympy-*", "mpmath-*", "_sounddevice_data/portaudio-binaries/*.dll")]
qt = ["Qt/qml", "Qt/translations", "examples", "scripts", "include", "typesystems", "glue", "*.app", "doc", "Qt/metatypes",
      "Qt/plugins/sqldrivers", "qmlls", "qmlformat", "qmllint", "lrelease", "lupdate", "svgtoqml", "libpyside6qml*"]
for fw in ("QtQuick*", "QtQml*", "QtPdf*", "QtDesigner*", "QtLabs*", "QtHelp", "QtTest", "QtUiTools", "QtShaderTools",
           "QtVirtualKeyboard*", "QtSql"):
    qt.append(f"Qt/lib/{fw}.framework")
    qt.append(f"{fw}.*")
    qt.append(f"{fw}")
pats += [os.path.join(Q, p) for p in qt]
n = 0
for p in pats:
    for x in glob.glob(p):
        if not os.path.realpath(x).startswith(os.path.realpath(R) + os.sep):
            continue                                  # never outside the app
        if os.path.isdir(x) and not os.path.islink(x):
            shutil.rmtree(x)
        else:
            os.remove(x)
        n += 1
for d, dirs, _f in os.walk(SP):
    for x in list(dirs):
        if x == "__pycache__":
            shutil.rmtree(os.path.join(d, x))
            dirs.remove(x)
print("trimmed", n, "items")
PY
# the wheels are often universal (Intel + Apple Silicon): keep only this Mac's half of each binary, like lipo -thin
python3 "$HERE/thin_macho.py" "$R" "$ARCH"

# the app itself: the same files as the Windows Setup's app folder
mkdir -p "$R/app/tools"
cp "$SRC/run.py" "$SRC/cli.py" "$SRC/README.md" "$R/app/"
python3 - "$SRC" "$R/app" <<'PY'
import os, shutil, sys
src, dst = sys.argv[1], sys.argv[2]
ign = shutil.ignore_patterns("__pycache__", "*.pyc")
shutil.copytree(os.path.join(src, "steady"), os.path.join(dst, "steady"), ignore=ign, dirs_exist_ok=True)
def ign2(d, names):
    out = set(ign(d, names))
    if d.replace("\\", "/").endswith("assets/models"):
        out |= {"sam", "lama"}                     # added below, LaMa packed
    return out
shutil.copytree(os.path.join(src, "assets"), os.path.join(dst, "assets"), ignore=ign2, dirs_exist_ok=True)
for f in ("selftest.py", "post.py", "make_demo.py", "ui_shots.py", "verify_install.py"):
    p = os.path.join(src, "tools", f)
    if os.path.isfile(p):
        shutil.copy2(p, os.path.join(dst, "tools", f))
PY
# the AI models: the same files and checks as installer/build_payload.sh
MOD="${MODELS:-$WORK/../models}"
mkdir -p "$MOD/sam" "$MOD/lama" "$R/app/assets/models/sam" "$R/app/assets/models/lama"
for f in vit_b-encoder-quant.onnx vit_b-decoder-quant.onnx; do
  [ -f "$MOD/sam/$f" ] || curl -fsSL -o "$MOD/sam/$f" "https://github.com/danielgatis/rembg/releases/download/v0.0.0/$f"
  cp "$MOD/sam/$f" "$R/app/assets/models/sam/"
done
[ -f "$MOD/lama/lama_fp32.onnx" ] || curl -fsSL -o "$MOD/lama/lama_fp32.onnx" \
  "https://github.com/sounak1125/RefBoard/releases/download/inpaint-model-v1/lama_fp32.onnx"
python3 - "$MOD/lama/lama_fp32.onnx" <<'PY'
import hashlib, sys
h = hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest()
assert h.startswith("1faef53"), "LaMa model checksum mismatch: " + h
PY
python3 -c "import onnx" 2>/dev/null || python3 -m pip install -q onnx
python3 "$HERE/pack_lama.py" "$MOD/lama/lama_fp32.onnx" "$R/app/assets/models/lama/lama_fp32.onnx"

# the oldest macOS the app supports: the highest macOS any of its wheels is tagged for
MINOS=$(python3 "$HERE/mac_minos.py" "$WORK/wheels")
VER=$(python3 -c "import re;print(re.search(r'__version__\s*=\s*\"([^\"]+)\"',open('$SRC/steady/__init__.py').read()).group(1))")
SHORT=$(python3 -c "import re;print(re.match(r'[0-9.]+','$VER').group(0).rstrip('.'))")
echo "Steady $VER for $ARCH, macOS $MINOS or newer"

# launcher, Info.plist, icon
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
  <key>CFBundleVersion</key><string>$VER</string>
  <key>CFBundleShortVersionString</key><string>$SHORT</string>
  <key>CFBundleExecutable</key><string>Steady</string>
  <key>CFBundleIconFile</key><string>Steady</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>LSMinimumSystemVersion</key><string>$MINOS</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSRequiresAquaSystemAppearance</key><false/>
  <key>NSMicrophoneUsageDescription</key><string>Steady records your voice-over only when you press Record.</string>
  <key>LSApplicationCategoryType</key><string>public.app-category.video</string>
  <key>CFBundleDocumentTypes</key><array><dict>
    <key>CFBundleTypeName</key><string>Video, photo or sound</string>
    <key>CFBundleTypeRole</key><string>Editor</string>
    <key>LSItemContentTypes</key><array><string>public.movie</string><string>public.image</string><string>public.audio</string></array>
  </dict></array>
</dict></plist>
PL
python3 - "$SRC/assets/steady.png" "$R/Steady.icns" <<'PY'
import sys
from PIL import Image
im = Image.open(sys.argv[1]).convert("RGBA")
im.save(sys.argv[2], format="ICNS", sizes=[(16, 16), (32, 32), (64, 64), (128, 128), (256, 256), (512, 512)])
PY

cat > "$B/READ ME FIRST.txt" <<TXT
STEADY for Mac - free, works offline. This copy is for $WHO, macOS $MINOS or newer.

INSTALL
1. Drag Steady into the Applications folder.
2. Open Steady from Applications. The first time, macOS says it can't check the app
   (Steady is free and not registered with Apple yet). Click Done.
3. Open System Settings > Privacy & Security. Scroll down to "Steady was blocked"
   and click Open Anyway, then confirm with your password.
   From then on, Steady opens like any other app.

IF IT STILL WON'T OPEN
Open Terminal (Applications > Utilities), paste this line and press Return:
   xattr -dr com.apple.quarantine /Applications/Steady.app
Then open Steady again.

Everything Steady needs is inside the app. Updates arrive inside Steady, like on Windows.
TXT

mkdir -p "$SRC/dist"
if [ "$(uname)" = "Darwin" ]; then
  # sign every binary ad hoc, innermost first, then the app: Apple Silicon refuses to run unsigned code
  find "$R" -type f \( -name "*.so" -o -name "*.dylib" -o -perm -u+x \) -print0 |
    while IFS= read -r -d '' f; do
      if file "$f" | grep -q "Mach-O"; then codesign --force --sign - "$f" 2>/dev/null || true; fi
    done
  find "$R" -name "*.framework" -type d -prune -print0 |
    while IFS= read -r -d '' f; do codesign --force --sign - "$f" 2>/dev/null || true; done
  codesign --force --sign - "$APP"
  codesign --verify --deep --strict "$APP" && echo "signature ok (ad hoc)"
  OUT="$SRC/dist/Steady-Mac-$NAME.dmg"
  D="$B/dmg"
  rm -f "$OUT"
  mkdir -p "$D"
  cp -R "$APP" "$D/" && cp "$B/READ ME FIRST.txt" "$D/" && ln -s /Applications "$D/Applications"
  hdiutil create -quiet -volname "Steady" -srcfolder "$D" -fs HFS+ -format UDZO -imagekey zlib-level=9 -ov "$OUT"
  rm -rf "${D:?}"
else
  OUT="$SRC/dist/Steady-Mac-$NAME.zip"
  rm -f "$OUT"
  (cd "$B" && zip -qry "$OUT" "Steady.app" "READ ME FIRST.txt")
fi
du -sh "$APP" "$OUT"
