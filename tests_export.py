"""One edit -> three formats (+ look, titles, audio rack) in a single render pass."""
import os, sys, subprocess, tempfile, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import cv2, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from steady.core import Stabilizer, ffmpeg_path
from steady.project import AudioRack, TextItem
from steady.look import Look
from tools.make_demo import make_demo
from tests_look import reference

def probe(ff, path):
    r = subprocess.run([ff, "-hide_banner", "-i", path], capture_output=True, text=True).stderr
    dur = [l for l in r.splitlines() if "Duration" in l][0].split("Duration:")[1].split(",")[0].strip()
    return dur, "Audio:" in r

def mean_vol(ff, path):
    r = subprocess.run([ff, "-hide_banner", "-i", path, "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True).stderr
    return float([l for l in r.splitlines() if "mean_volume" in l][0].split(":")[1].replace("dB", "").strip())

def main():
    from PySide6.QtWidgets import QApplication; app = QApplication.instance() or QApplication([])
    ff = ffmpeg_path(); d = tempfile.mkdtemp(); raw = os.path.join(d, "raw.mp4"); src = os.path.join(d, "src.mp4")
    make_demo(raw, seconds=3.0)
    subprocess.run([ff, "-y", "-loglevel", "error", "-i", raw, "-f", "lavfi", "-i", "sine=f=440:d=3", "-shortest", "-c:v", "libx264", "-c:a", "aac", src], check=True)
    s = Stabilizer(src); s.analyze(); s.ensure_centers()
    look = s.fit_look(Look(reference(), strength=0.8))
    plan = s.plan(60, "crop", look=look, look_strength=0.8, aspects=("16:9", "9:16", "1:1"))
    outs = [dict(path=os.path.join(d, f"o_{a.replace(':', 'x')}.mp4"), aspect=a) for a in ("16:9", "9:16", "1:1")]
    txt = [TextItem("STEADY", start=0.5, dur=2.0, anim="slide")]
    t = time.time(); s.export_many(outs, plan=plan, texts=txt, audio=AudioRack(gain_db=-6, fade_in=0.5), ensure_audio=True)
    print(f"[export] 3 formats in one pass: {time.time() - t:.1f}s")
    ref_vol = mean_vol(ff, src)
    for o in outs:
        c = cv2.VideoCapture(o["path"]); w, h, n = int(c.get(3)), int(c.get(4)), int(c.get(7)); dur, aud = probe(ff, o["path"])
        print(f"[export] {o['aspect']:5} -> {w}x{h}, {n} frames, duration {dur}, audio={aud}, mean volume {mean_vol(ff, o['path']):.1f} dB (source {ref_vol:.1f} dB)")
        assert aud and n == s.n
    # titles are really burned in
    c = cv2.VideoCapture(outs[0]["path"]); c.set(1, 45); a = c.read()[1]; c.set(1, 5); b = c.read()[1]
    diff = np.abs(a[int(a.shape[0] * 0.72):int(a.shape[0] * 0.92)].astype(int) - b[int(b.shape[0] * 0.72):int(b.shape[0] * 0.92)].astype(int)).mean()
    print(f"[export] title region differs between frame 5 (no title) and frame 45 (title): {diff:.1f}")
    assert diff > 4
    cv2.imwrite("/home/claude/exp_916.png", cv2.VideoCapture(outs[1]["path"]).read()[1])
    print("EXPORT PASS")

if __name__ == "__main__":
    main()
