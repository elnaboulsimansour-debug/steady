"""Multi-aspect master framing: 16:9, 9:16 and 1:1 windows that follow the subject, all from one edit.

Where is the subject?  (1) your locked subject, else automatically from
   - MOTION  : what moves differently from the camera (camera-compensated frame difference)
   - FACES   : Haar face detector (shifted down to the torso)
   - SALIENCY: spectral-residual saliency
Then each aspect gets a crop window that holds still inside a dead zone and glides when the subject leaves it
(smooth, "operator-like" motion) - never jittery.
"""
import cv2
import numpy as np
from scipy import ndimage

from .util import gaussian_smooth, h3

ASPECTS = {"16:9": 16 / 9, "9:16": 9 / 16, "1:1": 1.0}
OUT_SIZES = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080)}
_cascade = None
_DIS = None


def _dis():
    global _DIS
    if _DIS is None:
        _DIS = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    return _DIS


def spectral_residual(gray):
    """Saliency by spectral residual (Hou & Zhang 2007) - own implementation, no OpenCV-contrib API needed."""
    g = cv2.resize(gray, (128, max(8, int(128 * gray.shape[0] / gray.shape[1]))), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
    f = np.fft.fft2(g)
    logamp = np.log(np.abs(f) + 1e-6)
    res = logamp - cv2.blur(logamp, (3, 3))
    sal = np.abs(np.fft.ifft2(np.exp(res + 1j * np.angle(f)))) ** 2
    sal = cv2.GaussianBlur(sal.astype(np.float32), (0, 0), 2.5)
    sal = cv2.resize(sal, (gray.shape[1], gray.shape[0]), interpolation=cv2.INTER_LINEAR)
    return sal / max(1e-9, float(sal.max()))


def _rot(a, t, c):
    from .util import rot_matrix
    return rot_matrix(a, 1.0, t, c)


def _faces(gray):
    global _cascade
    if _cascade is None:
        try:
            _cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        except Exception:                     # builds without the detector: framing still works from motion + saliency
            _cascade = False
    if _cascade is False or _cascade.empty():          # no cascade file in this OpenCV build -> use motion + saliency only
        return []
    try:
        return _cascade.detectMultiScale(gray, 1.15, 5, minSize=(max(18, gray.shape[1] // 22),) * 2)
    except Exception:
        return []


def auto_centers(st, stride=3, tw=320, progress=None, cancel=None):
    """(n,2) subject centres in ORIGINAL full-res coordinates. Uses the locked subject when there is one."""
    if st.subj is not None:
        return st.subj["centers"].copy()
    n = st.n
    sc = tw / max(st.w, st.h)
    size = (int(st.w * sc), int(st.h * sc))
    cap = cv2.VideoCapture(st.read_path)
    idx, pts, hist = [], [], []
    gx, gy = np.meshgrid(np.arange(size[0], dtype=np.float32), np.arange(size[1], dtype=np.float32))
    B = 6                                                                  # long baseline -> slow subjects still stand out
    i = 0
    while True:
        ok, f = cap.read()
        if not ok or i >= n:
            break
        if cancel and cancel():
            raise InterruptedError
        g = cv2.cvtColor(cv2.resize(f, size, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        hist.append(g)
        if i % stride == 0:
            score = np.zeros(g.shape, np.float32)
            b = min(B, i)
            if b >= 1:                                                     # residual motion = optical flow - camera motion
                T = np.eye(3)
                for k in range(i - b + 1, i + 1):
                    dx, dy, da = st.steps[k]
                    T = h3(_rot(da, (dx * sc, dy * sc), (size[0] / 2, size[1] / 2))) @ T
                flow = _dis().calc(hist[i - b], g, None)
                cam = np.stack([T[0, 0] * gx + T[0, 1] * gy + T[0, 2] - gx, T[1, 0] * gx + T[1, 1] * gy + T[1, 2] - gy], -1)
                res = np.linalg.norm(flow - cam, axis=-1).astype(np.float32)
                res = cv2.GaussianBlur(np.where(res > 0.8, res, 0).astype(np.float32), (0, 0), 5.0)
                score += 1.6 * res / max(1.5, res.max())
            score += 0.45 * spectral_residual(g)
            fc = _faces(g)
            c = None
            if len(fc):
                x, y, w, h = max(fc, key=lambda r: r[2] * r[3])
                c = np.array([x + w / 2, y + h * 1.4])                      # face -> chest
            else:
                thr = max(np.percentile(score, 96), 0.55 * score.max())
                m = np.where(score >= thr, score, 0)
                if m.sum() > 1e-6:
                    ys, xs = np.mgrid[0:score.shape[0], 0:score.shape[1]]
                    c = np.array([(m * xs).sum() / m.sum(), (m * ys).sum() / m.sum()])
            if c is None:
                c = np.array([size[0] / 2, size[1] / 2])
            idx.append(i)
            pts.append(c / sc)
        if len(hist) > B + 1:
            hist[len(hist) - B - 2] = None
        i += 1
        if progress and i % 20 == 0:
            progress(min(0.99, i / max(1, n)))
    cap.release()
    pts = np.array(pts)
    pts = ndimage.median_filter(pts, size=(5, 1), mode="nearest")           # drop one-frame outliers
    full = np.stack([np.interp(np.arange(n), idx, pts[:, k]) for k in (0, 1)], 1)
    if progress:
        progress(1.0)
    return full


def stabilized_positions(st, plan, pts_raw):
    """Map points in the original frame to where they land in the stabilized output."""
    if getattr(plan, "homs", None) is not None:
        P = np.concatenate([pts_raw, np.ones((len(pts_raw), 1))], 1)
        q = np.einsum("nij,nj->ni", plan.homs, P)
        return q[:, :2] / q[:, 2:3]
    dx, dy, da = plan.corr[:, 0], plan.corr[:, 1], plan.corr[:, 2]
    z = plan.zoom
    cx, cy = st.w / 2, st.h / 2
    ca, sa = np.cos(da) * z, np.sin(da) * z
    px, py = pts_raw[:, 0] - cx, pts_raw[:, 1] - cy
    return np.stack([ca * px - sa * py + cx + dx, sa * px + ca * py + cy + dy], 1)


def _deadzone(x, dz):
    y = np.empty_like(x)
    y[0] = x[0]
    for i in range(1, len(x)):
        d = x[i] - y[i - 1]
        y[i] = y[i - 1] + (d - np.clip(d, -dz, dz))
    return y


def windows(st, plan, centers_raw, aspect, smooth_s=0.6, zoom=1.0):
    """Per-frame crop window (x0, y0, cw, ch) in stabilized-frame coordinates."""
    n, w, h = st.n, st.w, st.h
    ar = ASPECTS[aspect]
    cw, ch = (w, w / ar) if ar >= w / h else (h * ar, h)
    cw, ch = cw / zoom, ch / zoom
    c = stabilized_positions(st, plan, centers_raw)
    sig = max(0.5, smooth_s * st.fps)
    c = gaussian_smooth(c, sig * 0.6)
    out = np.stack([_deadzone(c[:, 0], 0.10 * cw), _deadzone(c[:, 1], 0.10 * ch)], 1)
    out = gaussian_smooth(out, sig * 0.5)
    x0 = np.clip(out[:, 0] - cw / 2, 0, w - cw)
    y0 = np.clip(out[:, 1] - ch / 2, 0, h - ch)
    return x0, y0, cw, ch


def render_crop(frame, x0, y0, cw, ch, out_w, out_h):
    s = out_w / cw
    M = np.float32([[s, 0, -x0 * s], [0, out_h / ch, -y0 * out_h / ch]])
    return cv2.warpAffine(frame, M, (out_w, out_h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
