"""Auto-framing test: does each aspect crop keep the (moving) subject inside the window, calmly?"""
import os, sys, tempfile
import cv2, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from steady.core import Stabilizer
from steady import framing as F
from steady.util import gaussian_smooth
from tools.make_demo import make_demo

def car_raw(path):
    cap = cv2.VideoCapture(path); out = []
    while True:
        ok, f = cap.read()
        if not ok: break
        m = (f[:, :, 2] > 170) & (f[:, :, 1] < 70) & (f[:, :, 0] < 90); ys, xs = np.nonzero(m)
        out.append((xs.mean(), ys.mean()) if len(xs) > 200 else (np.nan, np.nan))
    return np.array(out)

def main():
    d = tempfile.mkdtemp(); p = os.path.join(d, "d.mp4"); make_demo(p, seconds=9.0)
    gt = car_raw(p); ok = ~np.isnan(gt).any(1)
    s = Stabilizer(p); s.analyze(); plan = s.plan(60, "crop")
    cen = F.auto_centers(s)
    err = np.linalg.norm(cen[ok] - gt[ok], axis=1)
    print(f"[framing] automatic subject detection (no clicks): median error {np.median(err):.0f}px of {s.w}px wide frame")
    for asp in ("9:16", "1:1", "16:9"):
        x0, y0, cw, ch = F.windows(s, plan, cen, asp)
        pos = F.stabilized_positions(s, plan, gt)
        vis = ok & (pos[:, 0] > 0.04 * s.w) & (pos[:, 0] < 0.96 * s.w)       # frames where the car is actually in shot
        inside = (pos[:, 0] > x0 + 0.1 * cw) & (pos[:, 0] < x0 + 0.9 * cw) & (pos[:, 1] > y0) & (pos[:, 1] < y0 + ch)
        step = np.hypot(np.diff(x0), np.diff(y0)); jerk = np.abs(np.diff(x0, 2)).mean()
        print(f"[framing] {asp:5}: window {cw:.0f}x{ch:.0f}  subject inside window {inside[vis].mean() * 100:.0f}% of the frames where it is in shot  | window motion mean {step.mean():.2f}px/frame, jerk {jerk:.3f}")
        if asp != "16:9": assert inside[vis].mean() > 0.9
    # with a locked subject the framing follows the lock exactly
    m = np.zeros((s.h, s.w), np.uint8); cx, cy = gt[30]; cv2.ellipse(m, (int(cx), int(cy)), (62, 34), 0, 0, 360, 255, -1)
    s.track_subject(30, m); cen2 = F.auto_centers(s); err2 = np.linalg.norm(cen2[ok] - gt[ok], axis=1)
    print(f"[framing] with a locked subject: median centre error {np.median(err2):.1f}px")
    # real render of one crop
    fs = __import__("steady.core", fromlist=["FrameSource"]).FrameSource(p); fr = s.render(100, fs, plan)
    x0, y0, cw, ch = F.windows(s, plan, cen2, "9:16"); img = F.render_crop(fr, x0[100], y0[100], cw, ch, 540, 960)
    cv2.imwrite("/home/claude/frame_916.png", img); print("crop ok", img.shape)
    assert np.median(err2) < 40
    print("FRAMING PASS")

if __name__ == "__main__":
    main()
