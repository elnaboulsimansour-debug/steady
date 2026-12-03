#!/bin/sh
# Builds Steady.exe (needs: pip install ziglang). Output: installer/launcher/Steady.exe
cd "$(dirname "$0")" && python3 -m ziglang cc -target x86_64-windows-gnu -O2 -municode -Wl,--subsystem,windows \
  launcher.c launcher.rc -lshell32 -lgdi32 -luser32 -o Steady.exe
