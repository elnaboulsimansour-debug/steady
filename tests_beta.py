"""1.0 Beta: version labels and ordering, report redaction, and crash recovery end to end."""
import os, sys, time, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, ROOT); sys.path.insert(0, os.path.join(ROOT, "tools"))
from ui_shots import boot, pump, wait_idle
from steady import recovery as R
from steady import version_label
from steady.updater import newer
from steady.feedback import _redact
assert version_label("1.0.0-beta.1") == "Beta 1.0" and version_label("1.0.0-beta.3") == "Beta 1.0 (3)" and version_label("1.2.1") == "1.2.1"
from steady import file_stem
assert file_stem("1.0.0-beta.1") == "Steady-Beta-1.0" and file_stem("1.0.1") == "Steady-1.0.1"
assert newer("1.0.0-beta.2", "1.0.0-beta.1") and newer("1.0.0", "1.0.0-rc.1") and not newer("1.0.0-beta.1", "1.0.0")
assert "<you>" in _redact(r"C:\\Users\\Someone\\x.py") and "<you>" in _redact("/home/someone/x.py")
print("ok   VERSIONS + REDACTION")

# ---- an installed beta starts the next beta after an in-app update (the Beta 1 bug: run.py ignored the beta number)
import re as _re, shutil, subprocess, tempfile, zipfile
from steady import __version__ as CUR
tmp = tempfile.mkdtemp(prefix="steady_upd_")
inst = os.path.join(tmp, "inst")
os.makedirs(inst)
for f in ("run.py", "cli.py", "README.md"):
    shutil.copy2(os.path.join(ROOT, f), inst)
shutil.copytree(os.path.join(ROOT, "steady"), os.path.join(inst, "steady"), ignore=shutil.ignore_patterns("__pycache__"))
m = _re.match(r"(.*-beta\.)(\d+)$", CUR)
NEXT = f"{m.group(1)}{int(m.group(2)) + 1}" if m else CUR + "-beta.99"
zp = os.path.join(tmp, f"Steady-app-{NEXT}.zip")
with zipfile.ZipFile(zp, "w") as z:
    for f in ("run.py", "cli.py", "README.md"):
        z.write(os.path.join(inst, f), f)
    for d, _dirs, files in os.walk(os.path.join(inst, "steady")):
        for f in files:
            full = os.path.join(d, f)
            data = open(full, "rb").read()
            if f == "__init__.py" and os.path.basename(d) == "steady":
                data = data.replace(CUR.encode(), NEXT.encode())
            z.writestr(os.path.relpath(full, inst), data)
env = dict(os.environ, HOME=tmp, USERPROFILE=tmp)
code = f"import sys; sys.path.insert(0, {inst!r}); from steady import updater as U; U.install_app({zp!r}, {NEXT!r})"
subprocess.run([sys.executable, "-c", code], env=env, check=True)
out = subprocess.run([sys.executable, os.path.join(inst, "run.py"), "--about"], env=env, capture_output=True, text=True).stdout
assert out.split()[0] == NEXT, f"after the update the installed copy started {out!r}, not {NEXT}"
shutil.rmtree(tmp, ignore_errors=True)
from steady import updater as U
info = dict(requires=U.REQUIRES + U.SETUP_MARKERS)
assert not U.missing_modules(info), "this version must take the small app update"
import importlib.util
old = [x for x in info["requires"] if importlib.util.find_spec(x) is None]          # how Beta 1 checks
assert old == U.SETUP_MARKERS, "Beta 1 must see the marker as missing and take the full Setup"
print(f"ok   UPDATE {CUR} -> {NEXT} STARTS THE NEW VERSION; BETA 1 TAKES THE SETUP")

# ---- release files are found by role (Steady-Beta-1.0-Update.zip ...), whatever they are called
import json as _json
from steady import file_stem as _fs
st_ = _fs(NEXT)
from steady import EPOCH as _EP
_man = dict(version=NEXT, epoch=_EP, notes="n", requires=U.REQUIRES + U.SETUP_MARKERS,
            files={f"{st_}-Update.zip": dict(sha256="ab" * 32), f"{st_}-Setup.exe": dict(sha256="cd" * 32)},
            assets=dict(app=f"{st_}-Update.zip", setup=f"{st_}-Setup.exe"))
_rel = [dict(tag_name="v" + NEXT, prerelease=True, html_url="x", assets=[
    dict(name=n, browser_download_url="mem://" + n, size=1) for n in (f"{st_}-Update.zip", f"{st_}-Setup.exe", "steady-update.json")])]
_old_get = U._get
U._get = lambda url, timeout=10: _json.dumps(_man if url.endswith("steady-update.json") else _rel).encode()
try:
    info = U.check("someone/steady")
finally:
    U._get = _old_get
assert info and info["app"]["name"] == f"{st_}-Update.zip" and info["setup"]["name"] == f"{st_}-Setup.exe", info
assert U.plan(info) == "app"
print(f"ok   RELEASE FILES FOUND BY ROLE ({st_}-Update.zip, {st_}-Setup.exe)")

# ---- recovery: a project whose clip moved is found again (missing -> find_in -> relink -> parses)
from steady import manifest as MF
from steady.project import Project
tmp = tempfile.mkdtemp(prefix="steady_rel_")
a, b = os.path.join(tmp, "old"), os.path.join(tmp, "new", "deeper")
os.makedirs(a); os.makedirs(b)
clip = os.path.join(a, "clip.mp4")
shutil.copy2(os.path.join(ROOT, "assets", "samples", "sample_video.mp4"), clip)
from steady.app import probe
P = Project(); P.add_cluster(clip, probe(clip))
text = MF.export(P, dict(width=1280, height=720, fps=30))
assert not R.missing(text)
shutil.move(clip, os.path.join(b, "clip.mp4"))
miss = R.missing(text)
assert miss == [(clip, True)], miss
found = R.find_in(os.path.join(tmp, "new"), ["clip.mp4"])
fixed = R.relink(text, {clip: found["clip.mp4"]})
assert not R.missing(fixed) and MF.parse(fixed, probe)[0] is not None
shutil.rmtree(tmp, ignore_errors=True)
print("ok   MISSING MEDIA FOUND AND RELINKED")
# run 1: open a project, write the safety copy, "crash" (no shutdown)
app, w = boot((1366, 768))
w.new_project(os.path.join(ROOT, "assets", "samples", "sample_video.mp4")); wait_idle(app, w); pump(app, 1)
assert R.save_now() and os.path.isfile(R.COPY) and os.path.isfile(R.LOCK)
w.engine.stop(); w.photo_shutdown()
w.close(); w.deleteLater(); pump(app, 0.5)
# run 2: same machine, new window: the offer must appear and restore the clip
from steady.app import Main
from steady.settings import Store
w2 = Main(Store()); w2.resize(1366, 768); w2.show(); pump(app, 0.5)
assert w2._crashed_before, "unclean exit not noticed"
R.offer(w2); pump(app, 0.5)
assert w2.toast.isVisible() and w2.toast.btn.isVisible(), "no restore toast"
w2.toast._act(); t = time.time()
while not w2.project.clusters and time.time() - t < 60: pump(app, 0.2)
wait_idle(app, w2); pump(app, 2)
assert w2.project.clusters and "sample_video" in w2.project.clusters[0].take.path
t = time.time()
while os.path.isfile(R.COPY) and time.time() - t < 30: pump(app, 0.3)
assert not os.path.isfile(R.COPY), "the backup must go once the project is open again"
w2.shutdown()
assert not os.path.isfile(R.LOCK) and os.path.isfile(R.LAST), "clean exit did not keep the last project"
print("RECOVERY PASS")
