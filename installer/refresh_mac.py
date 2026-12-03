"""Refresh an existing Steady macOS zip with the current app code, assets and any new Python packages, without
re-downloading the Python runtime (build_mac.sh does a full build when python-build-standalone can be fetched).

  python installer/refresh_mac.py dist/Steady-macOS-AppleSilicon.zip arm64  out.zip
  python installer/refresh_mac.py dist/Steady-macOS-Intel.zip        x86_64 out.zip
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.dirname(HERE)
NEW_PACKAGES = ["sounddevice", "cffi", "pycparser"]          # added in 6.1 (sound playback in the audio studio)


def version():
    s = open(os.path.join(SRC, "steady", "__init__.py"), encoding="utf-8").read()
    return re.search(r'__version__\s*=\s*"([^"]+)"', s).group(1)


def main(old, arch, out):
    tmp = tempfile.mkdtemp(prefix="steady_mac_")
    subprocess.run(["unzip", "-q", old, "-d", tmp], check=True)
    R = os.path.join(tmp, "Steady.app", "Contents", "Resources")
    app = os.path.join(R, "app")
    ign = shutil.ignore_patterns("__pycache__", "*.pyc")
    shutil.rmtree(os.path.join(app, "steady"))
    shutil.copytree(os.path.join(SRC, "steady"), os.path.join(app, "steady"), ignore=ign)
    for f in ("run.py", "cli.py", "README.md"):
        shutil.copy2(os.path.join(SRC, f), app)
    for f in ("selftest.py", "post.py", "make_demo.py"):
        shutil.copy2(os.path.join(SRC, "tools", f), os.path.join(app, "tools"))

    def ign2(d, names):
        out_ = set(ign(d, names))
        if d.replace("\\", "/").endswith("assets/models"):
            out_ |= {"sam", "lama"}
        return out_
    shutil.copytree(os.path.join(SRC, "assets"), os.path.join(app, "assets"), ignore=ign2, dirs_exist_ok=True)

    # new packages: macOS wheels for this CPU, thinned like the rest of the bundle
    sp = os.path.join(R, "runtime", "lib", "python3.12", "site-packages")
    tgt = os.path.join(tmp, "_new")
    plats = ["macosx_11_0_arm64", "macosx_12_0_arm64"] if arch == "arm64" else ["macosx_10_9_x86_64", "macosx_10_15_x86_64"]
    plats += ["macosx_10_9_universal2", "macosx_11_0_universal2", "macosx_10_6_universal2"]
    cmd = [sys.executable, "-m", "pip", "install", "-q", "--no-deps", "--target", tgt, "--python-version", "3.12",
           "--implementation", "cp", "--abi", "cp312", "--only-binary=:all:"]
    for p in plats:
        cmd += ["--platform", p]
    subprocess.run(cmd + NEW_PACKAGES, check=True)
    subprocess.run([sys.executable, os.path.join(HERE, "thin_macho.py"), tgt, arch], check=True)
    for name in os.listdir(tgt):
        d = os.path.join(sp, name)
        if os.path.isdir(d):
            shutil.rmtree(d)
        elif os.path.exists(d):
            os.remove(d)
        shutil.move(os.path.join(tgt, name), d)
    shutil.rmtree(tgt)

    v = version()
    pl = os.path.join(tmp, "Steady.app", "Contents", "Info.plist")
    s = open(pl, encoding="utf-8").read()
    s = re.sub(r"(<key>CFBundleVersion</key><string>)[^<]*", r"\g<1>" + v, s)
    s = re.sub(r"(<key>CFBundleShortVersionString</key><string>)[^<]*", r"\g<1>" + v, s)
    open(pl, "w", encoding="utf-8").write(s)

    out = os.path.abspath(out)
    if os.path.exists(out):
        os.remove(out)
    tops = sorted(os.listdir(tmp))
    subprocess.run(["zip", "-qry", out] + tops, cwd=tmp, check=True)
    shutil.rmtree(tmp)
    print("wrote", out, round(os.path.getsize(out) / 2 ** 20, 1), "MiB")


if __name__ == "__main__":
    main(*sys.argv[1:4])
