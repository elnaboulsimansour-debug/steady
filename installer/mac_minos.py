"""Prints the oldest macOS version the Mac app supports: the highest macOS version any of its wheels is tagged for
(for example onnxruntime ...-macosx_14_0_arm64.whl -> 14.0). Used for Info.plist's LSMinimumSystemVersion, so an
older Mac shows a clear "needs a newer macOS" message instead of failing to start.

  python installer/mac_minos.py <wheels folder>          -> e.g. 14.0

(The binaries' own LC_BUILD_VERSION is not used: some wheels, PySide6 among them, carry a higher number there than
the macOS versions their tags and makers support.)
"""
import os
import re
import sys


def main(folder):
    best, who = (11, 0), None
    for name in os.listdir(folder):
        if not name.endswith(".whl"):
            continue
        for a, b in re.findall(r"macosx_(\d+)_(\d+)_", name):
            v = (int(a), int(b))
            if v > best:
                best, who = v, name
    if who:
        print(f"highest: {who}", file=sys.stderr)
    print(f"{best[0]}.{best[1]}")


if __name__ == "__main__":
    main(sys.argv[1])
