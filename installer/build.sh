#!/bin/sh
# Builds dist/Steady-Setup.exe - the fully offline installer.
#   1. installer/build_payload.sh ~/steady-build       (Python + Windows wheels + AI models, ~1 GB)
#   2. installer/build.sh ~/steady-build/payload
# Needs makensis (apt install nsis / brew install makensis / choco install nsis).
set -e
PAYLOAD="${1:-$HOME/steady-build/payload}"
cd "$(dirname "$0")/.." && mkdir -p dist && python3 tools/sync_version.py && \
  { python3 -c "import ziglang" 2>/dev/null && sh installer/launcher/build.sh || echo "(ziglang missing: keeping the existing Steady.exe)"; } && \
  python3 installer/make_art.py && makensis -V2 -DPAYLOAD="$PAYLOAD" installer/Steady.nsi
