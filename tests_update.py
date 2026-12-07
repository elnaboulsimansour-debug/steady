"""In-app updates, end to end against a local stand-in for GitHub:
check -> pick the small app update -> download -> SHA-256 -> unpack -> run.py starts the new version ->
a version that never opens is abandoned after two tries -> a damaged download changes nothing.

  python tests_update.py      -> UPDATE PASS"""
import hashlib
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import zipfile

R = os.path.dirname(os.path.abspath(__file__))


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def main():
    ok = []
    tmp = tempfile.mkdtemp()
    home = os.path.join(tmp, "home")
    os.makedirs(home)
    srv_dir = os.path.join(tmp, "srv")
    os.makedirs(srv_dir)
    # a fake 9.9.9 release: real package layout, a run.py that reports which code it got
    ver = "9.9.9"
    zp = os.path.join(srv_dir, f"Steady-app-{ver}.zip")
    with zipfile.ZipFile(zp, "w") as z:
        z.writestr("steady/__init__.py", f'__version__ = "{ver}"\nEPOCH = 2\n')   # real updates carry the epoch
        z.writestr("run.py", "import os, sys, steady\n"
                             "open(os.environ['MARK'], 'a').write(steady.__version__ + ' ' + os.path.dirname(steady.__file__) + '\\n')\n")
    from_files = {os.path.basename(zp): dict(sha256=sha(zp), size=os.path.getsize(zp))}
    man = dict(version=ver, epoch=2, notes="Faster everything.\nNew audio studio.", requires=["json"], files=from_files)
    json.dump(man, open(os.path.join(srv_dir, "steady-update.json"), "w"))

    class H(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=srv_dir, **k)

        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path.startswith("/repos/"):
                base = f"http://127.0.0.1:{self.server.server_port}"
                rel = dict(tag_name="v" + ver, body="notes", html_url=base + "/page", assets=[
                    dict(name=n, browser_download_url=f"{base}/{n}", size=os.path.getsize(os.path.join(srv_dir, n)))
                    for n in os.listdir(srv_dir)])
                if "/releases?" in self.path:          # like GitHub: a list, newest first, drafts and betas mixed in
                    body = json.dumps([dict(tag_name="v99.0.0", draft=True, assets=[]),
                                       dict(tag_name="v1.0.0-beta.0", prerelease=True, assets=[]), rel]).encode()
                else:
                    body = json.dumps(rel).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            super().do_GET()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    env = dict(os.environ, HOME=home, USERPROFILE=home, STEADY_UPDATE_API=f"http://127.0.0.1:{srv.server_port}",
               MARK=os.path.join(tmp, "mark.txt"), QT_QPA_PLATFORM="offscreen")
    code = r"""
import sys, json
sys.path.insert(0, %r)
from steady import updater as U
info = U.check("owner/steady")
kind = U.plan(info)
print(json.dumps(dict(version=info["version"], kind=kind)))
p = U.download(info[kind])
U.install_app(p, info["version"])
""" % R
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got == dict(version=ver, kind="app"), got
    cur = json.load(open(os.path.join(home, ".steady", "app", "current.json")))
    assert cur["version"] == ver and cur["fails"] == 0
    ok.append("CHECK + DOWNLOAD: the newer release is found, the small app update is chosen, its SHA-256 matches, it is unpacked")
    # run.py (the installed one) now starts the update
    r = subprocess.run([sys.executable, os.path.join(R, "run.py")], env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    line = open(env["MARK"]).read().strip().splitlines()[-1]
    assert line.startswith(ver + " ") and os.path.join(".steady", "app", ver) in line, line
    ok.append("START: the installed run.py starts the downloaded version (its own steady package, not the installed one)")
    # it never calls mark_good: after two starts it is abandoned and the installed copy starts
    subprocess.run([sys.executable, os.path.join(R, "run.py")], env=env, capture_output=True, text=True, timeout=60)
    cur = json.load(open(os.path.join(home, ".steady", "app", "current.json")))
    assert cur["fails"] == 2, cur
    code2 = r"""
import sys, runpy
sys.argv = [%r]
import builtins
real_import = builtins.__import__
def guard(name, *a, **k):
    if name == "steady.app":
        print("INSTALLED"); raise SystemExit(0)
    return real_import(name, *a, **k)
builtins.__import__ = guard
runpy.run_path(%r, run_name="__main__")
""" % (os.path.join(R, "run.py"), os.path.join(R, "run.py"))
    r = subprocess.run([sys.executable, "-c", code2], env=env, capture_output=True, text=True, timeout=60)
    assert "INSTALLED" in r.stdout, (r.stdout, r.stderr)
    assert len(open(env["MARK"]).read().strip().splitlines()) == 2
    ok.append("ROLLBACK: an update that fails to open twice is skipped and the installed version starts")
    # a damaged download changes nothing
    shutil.rmtree(os.path.join(home, ".steady"))
    with open(zp, "ab") as f:
        f.write(b"tampered")
    code3 = r"""
import sys
sys.path.insert(0, %r)
from steady import updater as U
info = U.check("owner/steady")
try:
    U.download(info["app"]); print("NO ERROR")
except ValueError as e:
    print("REFUSED", e)
""" % R
    r = subprocess.run([sys.executable, "-c", code3], env=env, capture_output=True, text=True, timeout=60)
    assert "REFUSED" in r.stdout and not os.path.exists(os.path.join(home, ".steady", "app")), (r.stdout, r.stderr)
    ok.append("INTEGRITY: a download whose SHA-256 does not match is refused and nothing is installed")
    # versions compare like people expect
    sys.path.insert(0, R)
    from steady.updater import newer
    assert newer("6.10.0", "6.9.9") and newer("v6.1.1", "6.1.0") and not newer("6.1.0-beta", "6.1.0") and not newer("6.1", "6.1.0")
    ok.append("VERSIONS: 6.10 > 6.9, betas sort before the release")
    srv.shutdown()
    for line in ok:
        print("ok  ", line)
    print("UPDATE PASS")


if __name__ == "__main__":
    main()
