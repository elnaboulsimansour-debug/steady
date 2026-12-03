"""Whole-app test: 2-clip timeline (trimmed, with a title) exported plain and as 9:16 + 1:1."""
import os, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, ROOT); sys.path.insert(0, os.path.join(ROOT, "tools"))
import cv2
from ui_shots import boot, pump, wait_idle
from make_demo import make_demo

d = tempfile.mkdtemp(); a, b = os.path.join(d, "a.mp4"), os.path.join(d, "b.mp4")
make_demo(a, 4.0, seed=5); make_demo(b, 4.0, seed=9)
app, w = boot()
w.new_project(a); wait_idle(app, w)
w.on_files([b], -1); pump(app, 0.3)
w.project.ripple_trim(0, "out", -2.5); w.project.ripple_trim(1, "out", -2.5)     # 1.5 s + 1.5 s
w.add_text(); w.project.texts[0].start, w.project.texts[0].dur = 0.5, 2.0; pump(app, 0.3)
w.activate(0); wait_idle(app, w)
fps = 30.0
def info(p):
    c = cv2.VideoCapture(p); return int(c.get(3)), int(c.get(4)), int(c.get(7)) / (c.get(5) or fps)
out = os.path.join(d, "final.mp4")
w.run_export(out, []); wait_idle(app, w, 250)
print("[project] 2 trimmed clips -> %dx%d, %.2f s (expected 3.00)" % info(out))
assert abs(info(out)[2] - 3.0) < 0.2
w.capture(); w.fr_on.setChecked(True); w.fr_asp[2].setChecked(False); pump(app, 0.3); wait_idle(app, w); wait_idle(app, w)
w.cl.settings = w.capture()
out2 = os.path.join(d, "multi.mp4"); w.run_export(out2, ["9:16", "1:1"]); wait_idle(app, w, 280)
for suf in ("9x16", "1x1"):
    p = os.path.join(d, f"multi_{suf}.mp4"); print(f"[project] {suf}: %dx%d, %.2f s" % info(p)); assert os.path.isfile(p)
w.engine.stop(); print("PROJECT EXPORT PASS")
