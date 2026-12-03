"""Pin a title to something that moves.

Put the title on the object (a car, a face, a sign) at any moment, press PIN TO OBJECT: Steady follows the patch
under the title through the whole time the title is on screen - forwards and backwards from that moment - and the
title moves with it. "Follow size and turn" also makes it grow, shrink and rotate with the object (what other apps call
2-point tracking). The track lives in the project (TextItem.pin) as offsets from where you placed it, so you can
still drag the title anywhere afterwards and it keeps following.

Tracking reuses Steady's subject trackers (texture first, colour as a fallback) with the camera motion from the
analysis as the starting guess, and the result is mapped through the clip's stabilization, so a pinned title sticks
to its object in the steadied picture you export.
"""
import math

import cv2
import numpy as np

from .subject import BoxTracker, MaskTracker

_I = np.array([[1.0, 0, 0], [0, 1.0, 0]])


def _stab_M(st, plan, j):
    """3x3 source px -> output px for frame j (identity when there is no plan)."""
    if plan is None:
        return np.eye(3)
    if getattr(plan, "homs", None) is not None:
        return np.asarray(plan.homs[j], np.float64)
    M = st._M(plan, j, st.w, st.h, 1.0)
    return np.vstack([M, [0, 0, 1]])


def _apply(H, x, y):
    v = H @ np.array([x, y, 1.0])
    return v[0] / v[2], v[1] / v[2]


def track(st, plan, ia, i0, i1, nx, ny, radius=0.07, progress=None, cancel=None, tw=720):
    """Follow the patch at normalized OUTPUT position (nx, ny) on source frame ia over source frames [i0, i1).

    Returns a dict for TextItem.pin: frames (source idx), dx, dy (normalized output offsets from frame ia),
    rot (degrees) and sc (scale) of the patch relative to frame ia."""
    i0, i1 = max(0, int(i0)), min(st.n, int(i1))
    ia = min(max(i0, int(ia)), i1 - 1)
    if i1 - i0 < 2:
        raise ValueError("The title is too short to pin")
    # where the title sits in the SOURCE picture at frame ia
    Ha = _stab_M(st, plan, ia)
    sx, sy = _apply(np.linalg.inv(Ha), nx * st.w, ny * st.h)
    sc = min(1.0, tw / max(st.w, st.h))
    size = (max(2, int(st.w * sc)), max(2, int(st.h * sc)))
    r = max(14, int(radius * min(size)))
    m0 = np.zeros((size[1], size[0]), np.uint8)
    cv2.circle(m0, (int(sx * sc), int(sy * sc)), r, 255, -1)
    if m0.sum() < 255 * 60:
        raise ValueError("Move the title onto the picture first")
    cap = cv2.VideoCapture(st.read_path)
    cap.set(cv2.CAP_PROP_POS_FRAMES, i0)
    frames = []
    for _ in range(i0, i1):
        ok, f = cap.read()
        if not ok:
            break
        frames.append(cv2.resize(f, size, interpolation=cv2.INTER_AREA))
        if cancel and cancel():
            cap.release()
            raise InterruptedError
        if progress and len(frames) % 10 == 0:
            progress(0.3 * len(frames) / max(1, i1 - i0))
    cap.release()
    n = len(frames)
    if n < 2:
        raise ValueError("Could not read the clip here")
    ia_l = min(ia - i0, n - 1)
    gray = lambda f: cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)

    def make():
        t = MaskTracker(gray(frames[ia_l]), m0, True)
        return (t, True) if t.textured else (BoxTracker(frames[ia_l], m0), False)

    Ms = [None] * n
    Ms[ia_l] = _I.copy()
    done = 0
    for direction in (1, -1):
        tr, textured = make()
        j = ia_l + direction
        while 0 <= j < n:
            if cancel and cancel():
                raise InterruptedError
            pred = st._cam_pred(i0 + j - direction, i0 + j, sc) if hasattr(st, "steps") and st.steps is not None else None
            f = frames[j]
            Ms[j], _ = tr.step(gray(f) if textured else f, pred)
            j += direction
            done += 1
            if progress and done % 8 == 0:
                progress(0.3 + 0.7 * done / max(1, n - 1))
    for k in range(n):
        if Ms[k] is None:
            Ms[k] = Ms[k - 1] if k else _I.copy()
    # tracked patch -> output picture: anchor point and a second point along the patch's x axis
    ax, ay = sx * sc, sy * sc
    out = dict(frames=[], dx=[], dy=[], rot=[], sc=[])
    for k, M in enumerate(Ms):
        j = i0 + k
        p = M[:, :2] @ np.array([ax, ay]) + M[:, 2]
        q = M[:, :2] @ np.array([ax + 40, ay]) + M[:, 2]
        H = _stab_M(st, plan, j)
        px, py = _apply(H, p[0] / sc, p[1] / sc)
        qx, qy = _apply(H, q[0] / sc, q[1] / sc)
        ang, ln = math.degrees(math.atan2(qy - py, qx - px)), math.hypot(qx - px, qy - py)
        out["frames"].append(j)
        out["dx"].append(px / st.w)
        out["dy"].append(py / st.h)
        out["rot"].append(ang)
        out["sc"].append(ln)
    b = ia_l
    bx, by, br, bs = out["dx"][b], out["dy"][b], out["rot"][b], max(1e-6, out["sc"][b])
    out["dx"] = [round(v - bx, 5) for v in out["dx"]]
    out["dy"] = [round(v - by, 5) for v in out["dy"]]
    out["rot"] = [round(((v - br + 180) % 360) - 180, 3) for v in out["rot"]]
    out["sc"] = [round(v / bs, 4) for v in out["sc"]]
    if progress:
        progress(1.0)
    return out


def at(it, t):
    """(dx, dy, rot_degrees, scale) for TextItem `it` at project time t; zeros when it is not pinned."""
    pin = getattr(it, "pin", None)
    if not pin or not pin.get("t"):
        return 0.0, 0.0, 0.0, 1.0
    ts = pin["t"]
    dx = float(np.interp(t, ts, pin["dx"]))
    dy = float(np.interp(t, ts, pin["dy"]))
    if pin.get("follow", "all") != "all":
        return dx, dy, 0.0, 1.0
    return dx, dy, float(np.interp(t, ts, pin["rot"])), float(np.interp(t, ts, pin["sc"]))
