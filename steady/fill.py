"""Edge fill: rebuild the empty border of a stabilized frame from neighbouring frames.

For every neighbour (nearest in time first):
  1. it is pre-aligned with the camera-motion estimate,
  2. residual misalignment (parallax, rolling shutter) is removed with dense optical flow measured on the
     overlap and extended smoothly into the hole,
  3. its exposure is matched to the current frame along the seam,
  4. it is blended in with a feathered edge.
Whatever no neighbour could cover is inpainted and softened instead of being mirrored.
"""
import cv2
import numpy as np

_K5 = np.ones((5, 5), np.uint8)


def _align(out, gray_out, wj, nv, ov, dis):
    h, w = out.shape[:2]
    f = min(1.0, 480.0 / max(h, w))
    sm = (max(8, int(w * f)), max(8, int(h * f)))
    go = cv2.resize(gray_out, sm, interpolation=cv2.INTER_AREA)
    gn = cv2.resize(cv2.cvtColor(wj, cv2.COLOR_BGR2GRAY), sm, interpolation=cv2.INTER_AREA)
    flow = dis.calc(go, gn, None)                                   # out(x) ~ nei(x + flow)
    m = cv2.erode(cv2.resize(ov.astype(np.uint8), sm, interpolation=cv2.INTER_NEAREST), np.ones((5, 5), np.uint8)).astype(np.float32)
    flow = np.clip(flow, -14, 14)
    sig = max(6.0, 0.06 * max(sm))
    den = cv2.GaussianBlur(m, (0, 0), sig) + 1e-3
    ext = np.stack([cv2.GaussianBlur(flow[..., k] * m, (0, 0), sig) / den for k in (0, 1)], -1)
    near = cv2.GaussianBlur(m, (0, 0), 2.0)[..., None]
    flow = flow * near + ext * (1 - near)                           # measured flow where we have it, extended elsewhere
    flow = cv2.resize(flow, (w, h), interpolation=cv2.INTER_LINEAR) / f
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    mx, my = gx + flow[..., 0].astype(np.float32), gy + flow[..., 1].astype(np.float32)
    al = cv2.remap(wj, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
    nvm = cv2.remap(nv.astype(np.uint8) * 255, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT) > 250
    return al, nvm


def _gain(out, wj, ov, hole_d):
    band = cv2.dilate(hole_d.astype(np.uint8), np.ones((41, 41), np.uint8)).astype(bool) & ov
    if band.sum() < 500:
        return np.ones(3, np.float32)
    g = (out[band].reshape(-1, 3).mean(0) + 1.0) / (wj[band].reshape(-1, 3).mean(0) + 1.0)
    return np.clip(g, 0.85, 1.18).astype(np.float32)


def fill_edges(out, valid, neighbors, max_used=6, neural=None):
    """out: warped frame (uint8 BGR). valid: bool mask of trustworthy pixels.
    neighbors: iterable of (warped_neighbour, warped_validity_255) in priority order."""
    hole = ~valid
    if not hole.any():
        return out
    h, w = out.shape[:2]
    hole_d = cv2.dilate(hole.astype(np.uint8), _K5).astype(bool)
    remaining, have = hole_d.copy(), np.zeros((h, w), bool)
    comp = np.zeros_like(out)
    gray_out = cv2.cvtColor(out, cv2.COLOR_BGR2GRAY)
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    used = 0
    for wj, wm in neighbors:
        nv = wm > 250
        if (remaining & nv).sum() < 40:
            continue
        ov = valid & nv
        if ov.sum() > 3000:
            wj, nv = _align(out, gray_out, wj, nv, ov, dis)
            g = _gain(out, wj, ov, hole_d)
            wj = np.clip(wj.astype(np.float32) * g, 0, 255).astype(np.uint8)
        cand = remaining & nv
        comp[cand] = wj[cand]
        have |= cand
        remaining &= ~cand
        used += 1
        if not remaining.any() or used >= max_used:
            break
    res = out.copy()
    a = np.where(hole, 1.0, cv2.GaussianBlur(hole_d.astype(np.float32), (0, 0), 2.5))[..., None]
    sel = have
    res[sel] = np.clip(a[sel] * comp[sel] + (1 - a[sel]) * out[sel], 0, 255).astype(np.uint8)
    left = remaining & hole
    if left.any() and neural is not None:                           # nothing saw this area: let the neural net paint it
        return neural(res, left)
    if left.any():                                                  # classical fallback: inpaint, then soften
        s = 0.5
        small = cv2.resize(res, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        ms = cv2.resize(left.astype(np.uint8) * 255, (small.shape[1], small.shape[0]), interpolation=cv2.INTER_NEAREST)
        ink = cv2.inpaint(small, ms, 5, cv2.INPAINT_TELEA)
        ink = cv2.resize(ink, (w, h), interpolation=cv2.INTER_LINEAR)
        ink = cv2.GaussianBlur(ink, (0, 0), 3.0)
        res[left] = ink[left]
    return res
