"""Auto-tune: profile the footage, then choose settings by MEASURING the trade-off (stability vs crop) instead of guessing."""
import math

import numpy as np

from .metrics import stability_score
from .util import gaussian_smooth


def profile(st):
    m, fps = st.motion, st.fps
    low = gaussian_smooth(m[:, :2], max(1.0, 0.3 * fps))
    hf = m[:, :2] - low
    rot = m[:, 2] - gaussian_smooth(m[:, 2:3], max(1.0, 0.3 * fps))[:, 0]
    dur = len(m) / fps
    return dict(shake_pct=100 * float(np.sqrt((hf ** 2).sum(1).mean())) / st.w, rot_deg=math.degrees(float(np.sqrt((rot ** 2).mean()))),
                pan_pct_s=100 * float(np.hypot(*np.diff(low, axis=0).T).sum()) / (st.w * max(dur, 1e-6)), seconds=dur,
                lost=float((st.conf < 0.05).mean()) if st.conf is not None else 0.0)


def recommend(st, crop_budget=1.15):
    """-> dict(smooth, edges, level, rs, mz, reasons, table). Picks the smallest smoothing that gets >=95 % of the best
    leftover jitter is invisible (<0.08 % of frame width) inside the crop budget - more smoothing than that only adds lag and zoom."""
    prof = profile(st)
    old = st.plan_
    rows = []
    for s in range(20, 96, 5):
        p = st.plan(s, "crop")
        path = st.motion + p.corr
        hf = path[:, :2] - gaussian_smooth(path[:, :2], max(1.0, 0.3 * st.fps))
        resid = 100 * float(np.sqrt((hf ** 2).sum(1).mean())) / st.w          # leftover jitter, % of frame width
        rows.append((s, float(stability_score(path)), float(p.zoom.mean()), float(p.zoom.max()), resid))
    st.plan_ = old
    ok = [r for r in rows if r[2] <= crop_budget] or rows[:1]
    good = [r for r in ok if r[4] <= 0.08]                                       # leftover jitter below ~0.8 px per 1000 px: invisible
    pick = good[0] if good else min(ok, key=lambda r: r[4])                      # smallest smoothing that is steady enough, else the steadiest allowed
    reasons = [f"Shake {prof['shake_pct']:.2f}% of frame width ({'strong' if prof['shake_pct'] > 1.5 else 'moderate' if prof['shake_pct'] > 0.5 else 'light'}).",
               f"Smoothness {pick[0]}: leftover jitter {pick[4]:.3f}% of width, average zoom {pick[2]:.2f}x (crop budget {crop_budget:.2f}x)." +
               ("" if good else " (budget limits how steady it can get)")]
    edges = "crop" if pick[3] <= 1.25 else "fill"
    if edges == "fill":
        reasons.append(f"Peak zoom {pick[3]:.2f}x would crop a lot, so FILL (keep the full frame) is suggested.")
    level = prof["rot_deg"] > 0.8
    if level:
        reasons.append(f"Roll shake {prof['rot_deg']:.1f} deg: level the horizon.")
    rs = prof["shake_pct"] > 1.2
    if rs:
        reasons.append("Fast shake: rolling-shutter wobble is likely visible; wobble fix suggested.")
    if prof["pan_pct_s"] > 40:
        reasons.append("Lots of intentional panning: smoothing kept moderate so pans are not delayed.")
    if prof["lost"] > 0.1:
        reasons.append(f"Tracking was lost on {prof['lost'] * 100:.0f}% of frames (blur/low texture): results may be weaker there.")
    return dict(smooth=pick[0], edges=("crop", "keep", "fill").index(edges), level=level, rs=rs, mz=int(round(min(200, max(130, pick[3] * 100 + 8)))), reasons=reasons,
                profile=prof, table=rows)
