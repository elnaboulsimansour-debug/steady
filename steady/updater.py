"""Updates from inside Steady (GitHub Releases).

How a release is published: tools/make_release.py builds (for 1.0.0-beta.1, named "Steady-Beta-1.0")
  Steady-Beta-1.0-Update.zip    the app itself (code + assets, no Python, no models) - a few MB
  steady-update.json            version, notes, SHA-256 of every file, which file is which, and the Python modules
                                the new code needs (this name never changes: every Steady looks for it)
  Steady-Beta-1.0-Setup.exe     the full Windows installer, for releases that need a new runtime
and they are attached to a GitHub release tagged v<version>.

How a PC updates:
  1. check()      - one small request to api.github.com/repos/<repo>/releases/latest (no account, nothing about the
                    user is sent; at most once a day, can be switched off in Settings).
  2. If every module the new code needs is already installed, the app zip is downloaded, its SHA-256 checked, and it
     is unpacked to ~/.steady/app/<version>. On the next start run.py starts that version instead of the installed
     one. If it fails to open twice in a row, Steady falls back to the installed version by itself.
  3. If the release needs a new runtime, Windows downloads the full Setup (checked the same way) and runs it
     silently, which restarts Steady; on a Mac the new zip is downloaded and shown in Finder.

Nothing is installed without the user pressing Update.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

from . import __version__

API = os.environ.get("STEADY_UPDATE_API", "https://api.github.com")
HOME = os.path.join(os.path.expanduser("~"), ".steady")
APPS = os.path.join(HOME, "app")
DL = os.path.join(HOME, "downloads")
UA = f"Steady/{__version__} (+updates)"
# third-party modules this version of the code imports; an app-only update is offered only if the PC has all of them
REQUIRES = ["cv2", "numpy", "scipy", "PySide6", "onnxruntime", "imageio_ffmpeg", "yaml", "sounddevice"]
# Markers no real module carries: an older Steady that does not know a marker sees it as missing and takes the full
# Setup instead of the small app zip. The first Beta 1.0 test builds had a launcher script (run.py) that ignored the
# beta number, so after an app-zip update they kept starting themselves - they must get the Setup, which replaces it.
SETUP_MARKERS = ["steady_runtime_b2"]


_PRE = {"dev": 0, "alpha": 1, "a": 1, "beta": 2, "b": 2, "rc": 3, "pre": 3}


def vtuple(v):
    """'v6.1.0' / '6.1' / '1.0.0-beta.2' / '1.0.0-rc1' -> comparable tuple.
    1.0.0-alpha < 1.0.0-beta.1 < 1.0.0-beta.2 < 1.0.0-rc.1 < 1.0.0 < 1.0.1"""
    s = str(v).strip().lstrip("vV")
    main, _, pre = s.partition("-")
    nums = [int(x) for x in re.findall(r"\d+", main)[:4]]
    nums += [0] * (4 - len(nums))
    if not pre:
        return tuple(nums) + (9, 0)                  # a final release beats any pre-release of it
    m = re.match(r"([a-zA-Z]*)\.?(\d*)", pre)
    kind = _PRE.get((m.group(1) or "pre").lower(), 0)
    n = int(m.group(2)) if m.group(2) else 0
    return tuple(nums) + (kind, n)


def newer(a, b):
    return vtuple(a) > vtuple(b)


def running_version():
    return __version__


def running_from_update():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.abspath(here).startswith(os.path.abspath(APPS))


def _get(url, timeout=10):
    from . import netsafe
    netsafe.check_url(url)                           # https only (a release could otherwise point at file://)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _candidates(repo, timeout, beta):
    """Published releases, highest version first. GitHub's /releases/latest skips pre-releases, so the list is
    read (drafts never count; pre-releases only when beta is on)."""
    rels = json.loads(_get(f"{API}/repos/{repo}/releases?per_page=20", timeout))
    if isinstance(rels, dict):                       # an error object, or a server that only knows /latest
        rels = [rels]
    out = [r for r in rels if isinstance(r, dict) and not r.get("draft") and not (r.get("prerelease") and not beta)]
    if not out:
        raise ValueError("No published releases yet")
    return sorted(out, key=lambda r: vtuple(r.get("tag_name", "0")), reverse=True)


def _pick_release(repo, timeout, beta):
    """The highest published release (kept for callers that only want one)."""
    return _candidates(repo, timeout, beta)[0]


def source(store=None):
    """The GitHub repository updates come from: Settings > Updates, else the one this build was made for
    (steady/update_source.txt, one line 'owner/repository'), else '' (not set up yet)."""
    v = (store.get("update_repo") if store is not None else "") or ""
    if valid_repo(v) and v != "steady-app/steady":          # the old placeholder never pointed anywhere
        return v.strip()
    try:
        f = os.path.join(os.path.dirname(os.path.abspath(__file__)), "update_source.txt")
        for line in open(f, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and valid_repo(line):
                return line
    except OSError:
        pass
    return ""


def valid_repo(repo):
    return bool(re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", (repo or "").strip()))


def check(repo, timeout=10, beta=True):
    """Newest release of `repo` ('owner/name') if it is newer than this Steady, else None. Raises on network errors."""
    if not valid_repo(repo):
        raise ValueError("Set the update source in Settings (owner/repository)")
    try:
        cands = _candidates(repo, timeout, beta)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            try:                                     # older servers / the test server: only /latest
                cands = [json.loads(_get(f"{API}/repos/{repo}/releases/latest", timeout))]
            except urllib.error.HTTPError as e2:
                if e2.code == 404:
                    raise ValueError(f"No releases found at github.com/{repo}") from None
                raise
        else:
            raise
    from . import EPOCH
    for rel in cands[:5]:                            # newest first; a release from an earlier epoch is skipped
        assets = {a["name"]: a for a in rel.get("assets", [])}
        man = None
        if "steady-update.json" in assets:
            man = json.loads(_get(assets["steady-update.json"]["browser_download_url"], timeout))
        try:
            ep = int((man or {}).get("epoch", 1))
        except (TypeError, ValueError):
            ep = 1
        if ep >= EPOCH:
            break
    else:
        return None
    ver = (man or {}).get("version") or rel.get("tag_name", "").lstrip("v")
    if not ver or not newer(ver, __version__):
        return None
    files = (man or {}).get("files", {})

    def asset(name):
        a = assets.get(name)
        if not a:
            return None
        return dict(name=name, url=a["browser_download_url"], size=a.get("size", 0), sha256=files.get(name, {}).get("sha256"))
    roles = (man or {}).get("assets", {})                      # which file is which (1.0 Beta and later)
    app_zip = asset(roles.get("app", "")) or asset(f"Steady-app-{ver}.zip")
    setup = asset(roles.get("setup", "")) or asset(f"Steady-{ver}-Setup.exe")
    mac = (asset(roles.get("mac-arm64" if _arm() else "mac-intel", ""))           # the .dmg for this Mac (1.0 Beta and later)
           or asset(f"Steady-{ver}-mac-{'arm64' if _arm() else 'intel'}.zip"))
    return dict(version=ver, notes=(man or {}).get("notes") or rel.get("body") or "", page=rel.get("html_url", ""),
                requires=(man or {}).get("requires", []), app=app_zip, setup=setup, mac=mac,
                published=rel.get("published_at", ""))


def _arm():
    import platform
    return platform.machine().lower() in ("arm64", "aarch64")


def missing_modules(info):
    import importlib.util
    return [m for m in info.get("requires", []) if m not in SETUP_MARKERS and importlib.util.find_spec(m) is None]


def plan(info):
    """'app' (small zip), 'setup' (Windows full installer), 'mac' (new app zip to drag in) or None (nothing usable)."""
    if info.get("app") and info["app"].get("sha256") and not missing_modules(info):
        return "app"
    if sys.platform == "win32" and info.get("setup") and info["setup"].get("sha256"):
        return "setup"
    if sys.platform == "darwin" and info.get("mac"):
        return "mac"
    return None


def download(item, progress=None, cancel=None):
    """Download an asset to ~/.steady/downloads and check its SHA-256. Returns the path."""
    from . import netsafe
    if not netsafe.file_name_ok(item.get("name")):           # the name becomes a path: no folders, no ../
        raise netsafe.Unsafe("Unsafe file name in the update")
    if not item.get("sha256"):                               # never install what cannot be checked
        raise netsafe.Unsafe("This update has no checksum to check it against, so Steady did not use it.")
    os.makedirs(DL, exist_ok=True)
    out = os.path.join(DL, item["name"])
    part = out + ".part"
    req = urllib.request.Request(netsafe.check_url(item["url"]), headers={"User-Agent": UA})
    h = hashlib.sha256()
    with urllib.request.urlopen(req, timeout=30) as r, open(part, "wb") as f:
        total = int(r.headers.get("Content-Length") or item.get("size") or 0)
        got = 0
        while True:
            if cancel and cancel():
                raise InterruptedError
            chunk = r.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)
            h.update(chunk)
            got += len(chunk)
            if progress and total:
                progress(min(0.99, got / total))
    want = item.get("sha256")
    if h.hexdigest().lower() != want.lower():
        os.remove(part)
        raise ValueError("The download is damaged (checksum does not match). Nothing was changed.")
    os.replace(part, out)
    if progress:
        progress(1.0)
    return out


def install_app(zip_path, version):
    """Unpack the app zip next to earlier updates and make it the one that starts next time."""
    from . import netsafe
    if not netsafe.version_ok(version):                     # the version becomes a folder name
        raise netsafe.Unsafe("The update has an invalid version number")
    os.makedirs(APPS, exist_ok=True)
    dest = os.path.join(APPS, version)
    tmp = dest + ".tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    with zipfile.ZipFile(zip_path) as z:
        netsafe.check_zip(z, tmp)                           # no absolute paths, drives or ../ in a release zip
        z.extractall(tmp)
    init = os.path.join(tmp, "steady", "__init__.py")
    if not os.path.isfile(init) or not os.path.isfile(os.path.join(tmp, "run.py")):
        shutil.rmtree(tmp, ignore_errors=True)
        raise ValueError("The update is incomplete")
    got = re.search(r'__version__\s*=\s*"([^"]+)"', open(init, encoding="utf-8").read())
    if not got or got.group(1) != version:
        shutil.rmtree(tmp, ignore_errors=True)
        raise ValueError("The update does not contain the expected version")
    _link_models(tmp)
    _remove(dest)
    os.replace(tmp, dest)
    with open(os.path.join(APPS, "current.json"), "w") as f:
        json.dump(dict(version=version, fails=0, installed=time.time()), f)
    for d in os.listdir(APPS):                              # keep this one and the one before it
        p = os.path.join(APPS, d)
        if os.path.isdir(p) and d not in (version, __version__) and not d.endswith(".tmp"):
            _remove(p)
    return dest


def _installed_root():
    r = os.environ.get("STEADY_INSTALLED_RUN")
    return os.path.dirname(r) if r else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _link_models(dest):
    """The AI models (hundreds of MB) are not in app updates: the update uses the installed copy's models folder."""
    src = os.path.join(_installed_root(), "assets", "models")
    dst = os.path.join(dest, "assets", "models")
    if not os.path.isdir(src) or os.path.lexists(dst):
        return
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    try:
        if sys.platform == "win32":
            import _winapi
            _winapi.CreateJunction(src, dst)              # a junction needs no admin rights
        else:
            os.symlink(src, dst, target_is_directory=True)
    except Exception:                                     # noqa
        pass                                              # the models stay where they are; AI tools then say so


def _remove(d):
    """Delete an update folder without ever following its models link into the installed copy."""
    if not os.path.lexists(d):
        return
    link = os.path.join(d, "assets", "models")
    try:
        if os.path.islink(link):
            os.unlink(link)
        elif sys.platform == "win32" and os.path.isdir(link) and getattr(os.path, "isjunction", lambda _p: False)(link):
            os.rmdir(link)                                # removes the junction, not what it points to
    except OSError:
        pass
    shutil.rmtree(d, ignore_errors=True)


def mark_good():
    """Called once the window is up: the running update works, reset its failure count."""
    if not running_from_update():
        return
    p = os.path.join(APPS, "current.json")
    try:
        d = json.load(open(p))
        if d.get("fails"):
            d["fails"] = 0
            json.dump(d, open(p, "w"))
    except Exception:                                       # noqa
        pass


def forget_updates():
    """Settings > Use the installed version: remove downloaded app updates."""
    if os.path.isdir(APPS):
        for d in os.listdir(APPS):
            _remove(os.path.join(APPS, d))
        shutil.rmtree(APPS, ignore_errors=True)


def run_setup(path):
    """Windows: run the full installer silently; it closes Steady's files, installs and starts Steady again."""
    flags = 0x00000008 | 0x00000200 if sys.platform == "win32" else 0    # DETACHED_PROCESS | NEW_PROCESS_GROUP
    subprocess.Popen([path, "/S", "/RELAUNCH"], creationflags=flags, close_fds=True)


def mac_bundle():
    """The Steady.app this copy of Steady runs from, or None (not a Mac app)."""
    p = os.path.realpath(sys.executable)
    i = p.find(".app/Contents/")
    if i < 0:
        return None
    app = p[:i + 4]
    return app if os.path.isfile(os.path.join(app, "Contents", "Info.plist")) else None


def can_replace_mac(app=None):
    """Mac: True when Steady may swap its own app for a new one: it runs from a folder the user can write to
    (Applications, normally), not from the opened .dmg or from a read-only quarantine copy."""
    app = app or (mac_bundle() if sys.platform == "darwin" else None)
    if not app or app.startswith("/Volumes/") or "/AppTranslocation/" in app:
        return False
    return os.access(os.path.dirname(app), os.W_OK) and os.access(app, os.W_OK)


def prepare_mac(dmg, app=None):
    """Mac: copies the new Steady.app out of the downloaded (already checked) .dmg into a hidden folder next to this
    one. Nothing is replaced yet; on any error the old app is untouched and this raises."""
    app = app or mac_bundle()
    if not app or not app.endswith(".app"):
        raise RuntimeError("not a Mac app")
    new = os.path.join(os.path.dirname(app), ".Steady-update.app")
    if os.path.lexists(new):
        shutil.rmtree(new, ignore_errors=True)
    mnt = tempfile.mkdtemp(prefix="steady-dmg-")
    subprocess.run(["hdiutil", "attach", "-nobrowse", "-readonly", "-noautoopen", "-mountpoint", mnt, dmg],
                   check=True, capture_output=True, timeout=600)
    try:
        src = os.path.join(mnt, "Steady.app")
        if not os.path.isfile(os.path.join(src, "Contents", "Info.plist")):
            raise RuntimeError("the download has no Steady.app")
        subprocess.run(["ditto", src, new], check=True, capture_output=True, timeout=1800)
    except Exception:
        shutil.rmtree(new, ignore_errors=True)
        raise
    finally:
        subprocess.run(["hdiutil", "detach", mnt, "-force"], capture_output=True, timeout=120)
        try:
            os.rmdir(mnt)
        except OSError:
            pass
    subprocess.run(["xattr", "-dr", "com.apple.quarantine", new], capture_output=True, timeout=300)
    if not os.path.isfile(os.path.join(new, "Contents", "MacOS", "Steady")):
        shutil.rmtree(new, ignore_errors=True)
        raise RuntimeError("the new app is incomplete")
    return new


def swap_mac(new, app=None, pid=None, reopen=True):
    """Mac: starts a small helper that waits for this Steady to close, puts the new app where the old one was
    (the old one is put back if the move fails), deletes the old one and opens the new one. Call, then quit."""
    import shlex
    app = app or mac_bundle()
    pid = int(pid or os.getpid())
    if not app or not app.endswith(".app") or not new.endswith(".app"):
        raise RuntimeError("not a Mac app")
    old = os.path.join(os.path.dirname(app), ".Steady-old.app")
    a, n, o = shlex.quote(app), shlex.quote(new), shlex.quote(old)
    script = (
        "#!/bin/bash\n"
        "# Steady update: wait for Steady to close, swap in the new app, open it\n"
        f"while kill -0 {pid} 2>/dev/null; do sleep 0.5; done\n"
        f"rm -rf {o}\n"
        f"if mv -f {a} {o}; then\n"
        f"  if mv -f {n} {a}; then rm -rf {o}; else mv -f {o} {a}; fi\n"
        "fi\n"
        + (f"open {a}\n" if reopen else "")
        + 'rm -f "$0"\n')
    fd, path = tempfile.mkstemp(prefix="steady-swap-", suffix=".sh")
    with os.fdopen(fd, "w") as f:
        f.write(script)
    os.chmod(path, 0o700)
    subprocess.Popen(["/bin/bash", path], start_new_session=True, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return path


def reveal(path):
    if sys.platform == "darwin":
        # a .dmg is opened (macOS shows its window with Steady and Applications); anything else is shown in Finder
        subprocess.Popen(["open", path] if path.lower().endswith(".dmg") else ["open", "-R", path])
    elif sys.platform == "win32":
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])


def restart():
    """Start Steady again (the new version, through run.py) and quit this one."""
    from PySide6.QtCore import QProcess
    from PySide6.QtWidgets import QApplication
    exe = sys.executable
    launcher = os.environ.get("STEADY_LAUNCHER")              # Steady.exe sets this; keeps the taskbar identity
    if launcher and os.path.isfile(launcher):
        QProcess.startDetached(launcher, [])
    else:
        run = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "run.py")
        installed = os.environ.get("STEADY_INSTALLED_RUN")
        QProcess.startDetached(exe, [installed if installed and os.path.isfile(installed) else run])
    QApplication.quit()


def due(store, gap=15 * 60):
    """Automatic check: every time Steady opens (not more than once in 15 minutes) and every few hours while it
    stays open. Beta 1.0 checked once a day only, so a release put out after that day's check waited a day."""
    try:
        return bool(store.get("update_check")) and time.time() - float(store.get("update_last") or 0) > gap
    except Exception:                                       # noqa
        return False


def notes_text(info, limit=600):
    t = re.sub(r"[#*`>]", "", info.get("notes") or "").strip()
    return t[:limit] + ("..." if len(t) > limit else "")
