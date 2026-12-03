#!/bin/bash
# Builds the OFFLINE payload for Steady-Setup.exe: a private Python 3.12 (python-build-standalone), every package
# as Windows wheels, FFmpeg (inside imageio-ffmpeg) and the AI models - so Setup downloads nothing.
#
#   installer/build_payload.sh [work_dir]      (Linux or macOS; needs curl, python3 with pip, ~2 GB free)
#   then: makensis -DPAYLOAD=<work_dir>/payload installer/Steady.nsi
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="$(dirname "$HERE")"
WORK="${1:-$HOME/steady-build}"
mkdir -p "$WORK" && cd "$WORK"

PBS="https://github.com/astral-sh/python-build-standalone/releases/download/20241016/cpython-3.12.7%2B20241016-x86_64-pc-windows-msvc-install_only.tar.gz"
[ -f py-win.tar.gz ] || curl -sSL -o py-win.tar.gz "$PBS"

if [ ! -d wheels-win ]; then
  python3 -m pip download --dest wheels-win --platform win_amd64 --python-version 3.12 --implementation cp \
    --abi cp312 --only-binary=:all: opencv-contrib-python numpy scipy pyyaml PySide6-Essentials imageio-ffmpeg \
    onnxruntime-directml faster-whisper sounddevice
fi
# added in 6.1: sounddevice (PortAudio) for sound in the preview and the Audio studio
ls wheels-win/sounddevice-*.whl >/dev/null 2>&1 || python3 -m pip download --dest wheels-win --platform win_amd64 \
  --python-version 3.12 --implementation cp --abi cp312 --only-binary=:all: sounddevice

rm -rf payload && mkdir -p payload
tar xzf py-win.tar.gz -C payload && mv payload/python payload/runtime
# faster-whisper pulls the CPU-only onnxruntime; the DirectML build provides the same module, so skip the CPU one
WHEELS=$(ls wheels-win/*.whl | grep -v "/onnxruntime-[0-9]")
python3 -m pip install --no-deps --no-index --target payload/runtime/Lib/site-packages --platform win_amd64 \
  --python-version 3.12 --implementation cp --abi cp312 --only-binary=:all: $WHEELS -q

# ---- trim what Steady never uses (debug symbols, headers, tests, Tk, Qt Quick/QML/Designer tools)
R=payload/runtime
find "$R" -name "*.pdb" -delete
rm -rf "$R/include" "$R/libs" "$R/Lib/test" "$R/Lib/idlelib" "$R/Lib/tkinter" "$R/Lib/turtledemo" "$R/tcl" \
       "$R"/DLLs/tcl*.dll "$R"/DLLs/tk*.dll "$R/DLLs/_tkinter.pyd"
SP="$R/Lib/site-packages"
rm -rf "$SP"/sympy "$SP"/mpmath "$SP"/sympy-* "$SP"/mpmath-*
Q="$SP/PySide6"
rm -rf "$Q"/translations "$Q"/qml "$Q"/examples "$Q"/scripts "$Q"/include "$Q"/typesystems "$Q"/glue \
       "$Q"/doc "$Q"/metatypes
rm -f "$Q"/*.exe "$Q"/Qt6Quick*.dll "$Q"/Qt6Qml*.dll "$Q"/Qt6Pdf*.dll "$Q"/Qt6Designer*.dll "$Q"/Qt6Help.dll \
      "$Q"/Qt6ShaderTools.dll "$Q"/Qt6Labs*.dll "$Q"/Qt6VirtualKeyboard*.dll "$Q"/Qt6Test.dll \
      "$Q"/QtQuick*.pyd "$Q"/QtQml*.pyd "$Q"/QtPdf*.pyd "$Q"/QtDesigner.pyd "$Q"/QtHelp.pyd "$Q"/QtUiTools.pyd \
      "$Q"/Qt6UiTools.dll "$Q"/opengl32sw.dll
rm -f "$SP"/_sounddevice_data/portaudio-binaries/libportaudio32bit*.dll "$SP"/_sounddevice_data/portaudio-binaries/libportaudioarm64*.dll \
      "$SP"/_sounddevice_data/portaudio-binaries/libportaudio.dylib
find "$SP" -name "__pycache__" -type d -prune -exec rm -rf {} +

# ---- the AI models, inside the app (Setup downloads nothing)
mkdir -p models/sam models/lama
for f in vit_b-encoder-quant.onnx vit_b-decoder-quant.onnx; do
  [ -f models/sam/$f ] || curl -sSL -o models/sam/$f "https://github.com/danielgatis/rembg/releases/download/v0.0.0/$f"
done
[ -f models/lama/lama_fp32.onnx ] || curl -sSL -o models/lama/lama_fp32.onnx \
  "https://github.com/sounak1125/RefBoard/releases/download/inpaint-model-v1/lama_fp32.onnx"
python3 - <<'EOF'
import hashlib
h = hashlib.sha256(open("models/lama/lama_fp32.onnx", "rb").read()).hexdigest()
assert h.startswith("1faef53"), "LaMa model checksum mismatch: " + h
EOF
# store LaMa's weights as float16 (compute stays float32, output within 1/255): keeps Setup under 400 MB
python3 -c "import onnx" 2>/dev/null || python3 -m pip install -q onnx
mkdir -p payload/models/sam payload/models/lama
cp models/sam/*.onnx payload/models/sam/
python3 "$HERE/pack_lama.py" models/lama/lama_fp32.onnx payload/models/lama/lama_fp32.onnx
du -sh payload/runtime payload/models
echo "payload ready: $WORK/payload"
