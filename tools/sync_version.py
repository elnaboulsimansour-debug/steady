"""One version everywhere: reads steady/__init__.py and writes it into the launcher's version resource
(installer/launcher/launcher.rc), the installer (installer/Steady.nsi) and the macOS build script.
build.sh runs this first; run it yourself after changing __version__ if you build by hand.

Windows needs four numbers: 1.0.0-beta.2 -> 1.0.0.2002 (beta), 1.0.0-rc.1 -> 1.0.0.3001, 1.0.0 -> 1.0.0.9000,
so later versions always have larger numbers."""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def numbers(v):
    main, _, pre = v.partition("-")
    n = [int(x) for x in re.findall(r"\d+", main)[:3]] + [0, 0, 0]
    if pre:
        m = re.match(r"([a-zA-Z]*)\.?(\d*)", pre)
        kind = {"alpha": 1, "a": 1, "beta": 2, "b": 2, "rc": 3}.get(m.group(1).lower(), 1)
        b = kind * 1000 + (int(m.group(2)) if m.group(2) else 0)
    else:
        b = 9000
    return n[0], n[1], n[2], b


def main():
    from steady import __version__ as v, version_label
    a, b, c, d = numbers(v)
    rc = os.path.join(ROOT, "installer", "launcher", "launcher.rc")
    s = open(rc, encoding="utf-8").read()
    s = re.sub(r"FILEVERSION [\d,]+", f"FILEVERSION {a},{b},{c},{d}", s)
    s = re.sub(r"PRODUCTVERSION [\d,]+", f"PRODUCTVERSION {a},{b},{c},{d}", s)
    s = re.sub(r'VALUE "FileVersion", "[^"]*"', f'VALUE "FileVersion", "{a}.{b}.{c}.{d}"', s)
    s = re.sub(r'VALUE "ProductVersion", "[^"]*"', f'VALUE "ProductVersion", "{v}"', s)
    open(rc, "w", encoding="utf-8").write(s)
    nsi = os.path.join(ROOT, "installer", "Steady.nsi")
    s = open(nsi, encoding="utf-8").read()
    s = re.sub(r'!define VERSION\s+"[^"]*"', f'!define VERSION    "{v}"', s)
    s = re.sub(r'!define VLABEL\s+"[^"]*"', f'!define VLABEL     "{version_label(v)}"', s)
    s = re.sub(r'!define VNUM\s+"[^"]*"\n', "", s)
    s = s.replace(f'!define VLABEL     "{version_label(v)}"', f'!define VLABEL     "{version_label(v)}"\n!define VNUM       "{a}.{b}.{c}.{d}"', 1)
    open(nsi, "w", encoding="utf-8").write(s)
    mac = os.path.join(ROOT, "installer", "build_mac.sh")
    if os.path.isfile(mac):
        s = open(mac, encoding="utf-8").read()
        s = re.sub(r"(<key>CFBundleVersion</key><string>)[^<]*(</string>)", rf"\g<1>{a}.{b}.{c}\g<2>", s)
        s = re.sub(r"(<key>CFBundleShortVersionString</key><string>)[^<]*(</string>)", rf"\g<1>{a}.{b}\g<2>", s)
        open(mac, "w", encoding="utf-8").write(s)
    print(f"version {v}  ({version_label(v)}, Windows {a}.{b}.{c}.{d}) -> launcher.rc, Steady.nsi, build_mac.sh")


if __name__ == "__main__":
    main()
