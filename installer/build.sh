#!/bin/sh
# Builds dist/Steady-Setup.exe - the fully offline installer.
#   1. installer/build_payload.sh ~/steady-build       (Python + Windows wheels + AI models, ~1 GB)
#   2. installer/build.sh ~/steady-build/payload
# Needs makensis (apt install nsis / brew install makensis / choco install nsis).
#
# Code signing (optional, removes the SmartScreen "unknown publisher" warning once the certificate has a reputation):
#   STEADY_SIGN_PFX=/path/cert.pfx STEADY_SIGN_PASS=... installer/build.sh <payload>
# signs Steady.exe and the Setup with osslsigncode (Linux/macOS: apt install osslsigncode) or signtool (Windows),
# with an RFC 3161 timestamp so the signature outlives the certificate. Without the variables nothing is signed.
set -e
PAYLOAD="${1:-$HOME/steady-build/payload}"
TS="${STEADY_SIGN_TS:-http://timestamp.digicert.com}"

sign() {
  [ -n "$STEADY_SIGN_PFX" ] || return 0
  [ -f "$1" ] || return 0
  if command -v osslsigncode >/dev/null 2>&1; then
    osslsigncode sign -pkcs12 "$STEADY_SIGN_PFX" -pass "$STEADY_SIGN_PASS" -n "Steady" \
      -i "https://elnaboulsimansour-debug.github.io/steady/" -h sha256 -ts "$TS" -in "$1" -out "$1.signed" && mv "$1.signed" "$1"
  elif command -v signtool >/dev/null 2>&1; then
    signtool sign /f "$STEADY_SIGN_PFX" /p "$STEADY_SIGN_PASS" /fd sha256 /tr "$TS" /td sha256 /d "Steady" "$1"
  else
    echo "signing asked for, but neither osslsigncode nor signtool is installed" >&2
    exit 1
  fi
  echo "signed $1"
}

cd "$(dirname "$0")/.." && mkdir -p dist && python3 tools/sync_version.py
{ python3 -c "import ziglang" 2>/dev/null && sh installer/launcher/build.sh || echo "(ziglang missing: keeping the existing Steady.exe)"; }
sign installer/launcher/Steady.exe
if [ -f tools/film/engine.py ]; then python3 installer/make_art.py; else echo "(film engine not here: using the committed installer art)"; fi
makensis -V2 -DPAYLOAD="$PAYLOAD" installer/Steady.nsi
sign dist/Steady-Setup.exe
