"""Mac self-update: finding the running app, when it may be replaced, copying the new app out of the .dmg, and the
helper that swaps the apps once Steady has closed (and puts the old one back if the swap fails).
On Linux, hdiutil/ditto/xattr are simulated; the swap helper runs for real (bash, mv). Prints MAC UPDATE PASS."""
import os
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from steady import updater as U  # noqa: E402


def ok(cond, what):
    print(("ok   " if cond else "FAIL ") + what, flush=True)
    if not cond:
        sys.stdout.flush()
        sys.exit(1)


def make_app(where, marker):
    app = os.path.join(where, "Steady.app")
    os.makedirs(os.path.join(app, "Contents", "MacOS"), exist_ok=True)
    os.makedirs(os.path.join(app, "Contents", "Resources", "runtime", "bin"), exist_ok=True)
    open(os.path.join(app, "Contents", "Info.plist"), "w").write("<plist/>")
    open(os.path.join(app, "Contents", "MacOS", "Steady"), "w").write("#!/bin/bash\n")
    open(os.path.join(app, "Contents", "Resources", "runtime", "bin", "python3"), "w").write("")
    open(os.path.join(app, "marker.txt"), "w").write(marker)
    return app


def marker(app):
    try:
        return open(os.path.join(app, "marker.txt")).read()
    except OSError:
        return None


def wait_gone(path, secs=15):
    t = time.time()
    while os.path.exists(path) and time.time() - t < secs:
        time.sleep(0.2)
    return not os.path.exists(path)


def main():
    d = tempfile.mkdtemp(prefix="steady-mac-")
    apps = os.path.join(d, "Applications")
    os.makedirs(apps)
    app = make_app(apps, "old")

    # 1. the running app is found from the bundled Python's path
    real_exe = sys.executable
    sys.executable = os.path.join(app, "Contents", "Resources", "runtime", "bin", "python3")
    ok(U.mac_bundle() == os.path.realpath(app), "finds Steady.app from the bundled Python")
    sys.executable = real_exe
    ok(U.mac_bundle() is None or ".app/Contents/" in os.path.realpath(real_exe), "not a Mac app: no bundle")

    # 2. when it may replace itself
    ok(U.can_replace_mac(app), "may replace an app in a folder the user can write to")
    ok(not U.can_replace_mac("/Volumes/Steady/Steady.app"), "never from the opened .dmg")
    ok(not U.can_replace_mac("/private/var/folders/x/AppTranslocation/y/d/Steady.app"), "never from a quarantine copy")

    # 3. copying the new app out of the .dmg (hdiutil/ditto/xattr simulated here; the release workflow's mac job
    #    does the same with the real .dmg on a real Mac)
    fake = True
    content = os.path.join(d, "dmg-content")
    os.makedirs(content)
    make_app(content, "new")
    real_run = subprocess.run
    calls = []

    def run(cmd, **kw):
        calls.append(cmd[0])
        if cmd[0] == "hdiutil" and cmd[1] == "attach":
            src = content if not cmd[-1].endswith("empty.dmg") else os.path.join(d, "nothing")
            os.makedirs(src, exist_ok=True)
            shutil.copytree(src, cmd[cmd.index("-mountpoint") + 1], dirs_exist_ok=True)
        elif cmd[0] == "ditto":
            shutil.copytree(cmd[1], cmd[2])
        return subprocess.CompletedProcess(cmd, 0, b"", b"")
    if fake:
        U.subprocess.run = run
    try:
        new = U.prepare_mac(os.path.join(d, "Steady-Mac-Apple-Silicon.dmg"), app=app)
    finally:
        U.subprocess.run = real_run
    ok(os.path.basename(new) == ".Steady-update.app" and marker(new) == "new", "the new app is copied next to the old one")
    ok(marker(app) == "old", "the old app is untouched until Steady closes")
    if fake:
        ok(calls[:2] == ["hdiutil", "ditto"] and "xattr" in calls, "mounts, copies, detaches and clears quarantine")

    # 4. a broken download changes nothing
    if fake:
        U.subprocess.run = run
        try:
            U.prepare_mac(os.path.join(d, "empty.dmg"), app=app)
            raised = False
        except RuntimeError:
            raised = True
        finally:
            U.subprocess.run = real_run
        ok(raised and not os.path.exists(os.path.join(apps, ".Steady-update.app")) and marker(app) == "old",
           "a download without Steady.app raises and leaves the old app")
        U.subprocess.run = run
        try:
            new = U.prepare_mac(os.path.join(d, "Steady-Mac-Apple-Silicon.dmg"), app=app)
        finally:
            U.subprocess.run = real_run

    # 5. the swap waits for Steady to close, then puts the new app in place (real bash and mv)
    waiter = subprocess.Popen(["sleep", "1.5"])
    script = U.swap_mac(new, app=app, pid=waiter.pid, reopen=False)
    time.sleep(0.6)
    ok(marker(app) == "old", "nothing is swapped while Steady is still open")
    waiter.wait()
    ok(wait_gone(script), "the helper finishes and deletes itself")
    ok(marker(app) == "new", "after Steady closes, the new app is where the old one was")
    ok(not os.path.exists(os.path.join(apps, ".Steady-old.app")) and not os.path.exists(new), "no leftovers")

    # 6. if the new app can't be moved in, the old one is put back
    script = U.swap_mac(os.path.join(apps, ".Steady-missing.app"), app=app, pid=999999, reopen=False)
    ok(wait_gone(script), "the helper finishes")
    ok(marker(app) == "new" and not os.path.exists(os.path.join(apps, ".Steady-old.app")),
       "a failed swap leaves the working app in place")

    # 7. names are quoted: a folder with spaces and quotes still works
    odd = os.path.join(d, "My Apps 'x'")
    os.makedirs(odd)
    app2 = make_app(odd, "old")
    new2 = os.path.join(odd, ".Steady-update.app")
    shutil.copytree(os.path.join(content, "Steady.app"), new2)
    script = U.swap_mac(new2, app=app2, pid=999999, reopen=False)
    ok(wait_gone(script) and marker(app2) == "new", "paths with spaces and quotes are safe")

    shutil.rmtree(d, ignore_errors=True)
    print("MAC UPDATE PASS", flush=True)


if __name__ == "__main__":
    main()
