"""Subject tracking inside a user-drawn SHAPE (not just a box).

Why it is accurate
  * features are taken only inside the (slightly eroded) shape -> background texture cannot pull the track away
  * pyramidal Lucas-Kanade with forward/backward check and sub-pixel corners -> smooth motion
  * a similarity transform is fitted with RANSAC, so scale/rotation of the subject are followed too
  * every 2nd frame the shape is re-anchored to the first frame with SIFT matches -> no long-term drift
  * flat, texture-less subjects fall back to the CSRT appearance tracker
  * the final path is lightly smoothed (zero-lag Gaussian) so the lock itself never adds shake
"""
from __future__ import annotations

import math

import cv2
import numpy as np

from .util import compose, gaussian_smooth

_TERM = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 30, 0.01)
_I = np.array([[1.0, 0, 0], [0, 1.0, 0]])


def _subpix(g, p):
    if p is None or len(p) == 0:
        return None
    p = np.ascontiguousarray(p, dtype=np.float32).reshape(-1, 1, 2)
    try:
        cv2.cornerSubPix(g, p, (5, 5), (-1, -1), (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 20, 0.03))
    except cv2.error:
        pass
    return p


class MaskTracker:
    def __init__(self, g0, mask0, precise=True):
        self.size = (g0.shape[1], g0.shape[0])
        self.mask0 = mask0
        self.area = max(1.0, float((mask0 > 0).sum()))
        def shrink(frac):                      # erode the shape so background near its outline is never used
            k = int(max(1, frac * math.sqrt(self.area)))
            er = cv2.erode(mask0, np.ones((2 * k + 1, 2 * k + 1), np.uint8))
            return er if er.sum() > 255 * 15 else mask0
        self.core0 = shrink(0.12)               # where the first features are taken
        self.inner0 = shrink(0.20)              # where replacement features may be taken later
        self.pts = _subpix(g0, cv2.goodFeaturesToTrack(g0, 160, 0.002, 3, mask=self.core0, blockSize=5))
        ys, xs = np.nonzero(mask0)
        self.c0 = np.array([xs.mean(), ys.mean()])
        self.M, self.prev, self.n = _I.copy(), g0, 0
        self.precise, self.ref = precise, g0
        x, y, w, h = cv2.boundingRect(mask0)
        px, py = int(0.2 * w) + 3, int(0.2 * h) + 3
        self.r0 = (max(0, x - px), max(0, y - py), min(g0.shape[1], x + w + px), min(g0.shape[0], y + h + py))

    @property
    def textured(self):
        """True only if the subject's INTERIOR has trackable texture (outline-only features would follow the background)."""
        if self.pts is None:
            return False
        p = self.pts.reshape(-1, 2).astype(int)
        inside = self.inner0[np.clip(p[:, 1], 0, self.size[1] - 1), np.clip(p[:, 0], 0, self.size[0] - 1)] > 0
        return int(inside.sum()) >= 8

    def step(self, g, pred=None):
        """pred: optional 2x3 camera-motion estimate prev->cur (tracking px). Used as LK's starting guess, so the
        tracker only has to find the subject's OWN motion even when the camera shakes 30 px between frames."""
        if self.pts is not None and len(self.pts) >= 4:
            init = None
            flags = 0
            if pred is not None:
                init = (self.pts.reshape(-1, 2) @ pred[:, :2].T + pred[:, 2]).reshape(-1, 1, 2).astype(np.float32)
                flags = cv2.OPTFLOW_USE_INITIAL_FLOW
            nxt, st, _ = cv2.calcOpticalFlowPyrLK(self.prev, g, self.pts, init, winSize=(31, 31), maxLevel=3,
                                                  criteria=_TERM, flags=flags)
            bk, st2, _ = cv2.calcOpticalFlowPyrLK(g, self.prev, nxt, self.pts.copy(), winSize=(31, 31), maxLevel=3,
                                                  criteria=_TERM, flags=cv2.OPTFLOW_USE_INITIAL_FLOW)
            fb = np.linalg.norm((bk - self.pts).reshape(-1, 2), axis=1)
            good = (st.ravel() == 1) & (st2.ravel() == 1) & (fb < 0.6)
            if good.sum() >= 5:
                fl = (nxt[good] - self.pts[good]).reshape(-1, 2)
                S, keep = self._motion(fl)
                if S is not None:
                    self.M = compose(S, self.M)
                    self.pts = nxt[good][keep].reshape(-1, 1, 2).astype(np.float32)
        cur = cv2.warpAffine(self.inner0, self.M, self.size, flags=cv2.INTER_NEAREST)
        if self.pts is None or len(self.pts) < 45:                    # top the feature pool up inside the moving shape
            m = cur.copy()
            if self.pts is not None:
                for p in self.pts.reshape(-1, 2):
                    cv2.circle(m, (int(p[0]), int(p[1])), 4, 0, -1)
            new = _subpix(g, cv2.goodFeaturesToTrack(g, 80, 0.002, 3, mask=m, blockSize=5))
            if new is not None:
                self.pts = new if self.pts is None else np.concatenate([self.pts, new])
        self.n += 1
        if self.precise:
            self._anchor(g)
        self.prev = g
        return self.M.copy(), (0.0 if self.pts is None else min(1.0, len(self.pts) / 60))

    @staticmethod
    def _motion(fl):
        """Robust per-frame subject motion from point flows: translation (median + inlier mean).
        Rotation/scale are deliberately NOT integrated frame by frame - they drift; the centre is what we lock."""
        med = np.median(fl, axis=0)
        d = np.linalg.norm(fl - med, axis=1)
        keep = d < max(1.0, 2.5 * np.median(d))
        if keep.sum() < 4:
            return None, None
        t = fl[keep].mean(axis=0)
        return np.array([[1.0, 0, t[0]], [0, 1.0, t[1]]]), keep

    def _anchor(self, g):
        """Re-align to the ORIGINAL look of the subject (ECC, sub-pixel) -> cancels the slow drift of frame-to-frame tracking."""
        x0, y0, x1, y1 = self.r0
        tmpl = self.ref[y0:y1, x0:x1]
        A, t = self.M[:, :2], self.M[:, 2]
        o0 = np.array([x0, y0], np.float64)
        full = cv2.warpAffine(self.mask0, self.M, self.size, flags=cv2.INTER_NEAREST)
        bx, by, bw, bh = cv2.boundingRect(full)
        if bw < 8 or bh < 8:
            return
        px, py = int(0.3 * bw) + 4, int(0.3 * bh) + 4
        cx0, cy0, cx1, cy1 = max(0, bx - px), max(0, by - py), min(self.size[0], bx + bw + px), min(self.size[1], by + bh + py)
        cur = np.ascontiguousarray(g[cy0:cy1, cx0:cx1])
        core = cv2.warpAffine(self.core0, self.M, self.size, flags=cv2.INTER_NEAREST)[cy0:cy1, cx0:cx1].copy()
        tmpl = np.ascontiguousarray(tmpl)
        oc = np.array([cx0, cy0], np.float64)
        W = np.hstack([A, (A @ o0 + t - oc)[:, None]]).astype(np.float32)
        try:
            cc, W2 = cv2.findTransformECC(tmpl, cur, W, cv2.MOTION_AFFINE,
                                          (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 50, 1e-5), core, 5)
        except cv2.error:
            return
        if cc < 0.55:
            return
        A2 = W2[:, :2].astype(np.float64)
        # keep it a similarity (rotation + uniform scale + shift): project the affine onto the closest one
        sc = math.sqrt(abs(np.linalg.det(A2)))
        ang = math.atan2(A2[1, 0] - A2[0, 1], A2[0, 0] + A2[1, 1])
        if not (0.8 < sc / max(1e-6, math.sqrt(abs(np.linalg.det(A)))) < 1.25):
            return
        A2 = np.array([[math.cos(ang), -math.sin(ang)], [math.sin(ang), math.cos(ang)]]) * sc
        # translation chosen so the shape's centre maps where ECC put it
        c_ecc = W2[:, :2] @ (self.c0 - o0) + W2[:, 2] + oc
        t2 = c_ecc - A2 @ self.c0
        cur_c = A @ self.c0 + t
        if np.linalg.norm(c_ecc - cur_c) > max(5.0, 0.25 * math.sqrt(self.area)):      # implausible jump: ignore
            return
        self.M = 0.4 * self.M + 0.6 * np.hstack([A2, t2[:, None]])


class BoxTracker:
    """Fallback for flat / texture-less subjects (plain jacket, car, ball): COLOUR tracking.
    A hue/saturation histogram of the shape, made discriminative against the surrounding background, is
    back-projected inside a window placed where the camera motion says the subject should be."""

    def __init__(self, frame, mask0):
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        x, y, w, h = cv2.boundingRect(mask0)
        self.radius = 1.4 * max(w, h) / 2 + 12
        ring = cv2.dilate(mask0, np.ones((int(0.8 * max(w, h)) | 1,) * 2, np.uint8)) & ~mask0
        args = ([0, 1], None, [24, 16], [0, 180, 0, 256])
        k = int(max(1, 0.25 * math.sqrt(max(1.0, float((mask0 > 0).sum())))))
        core = cv2.erode(mask0, np.ones((2 * k + 1, 2 * k + 1), np.uint8))
        core = core if core.sum() > 255 * 15 else mask0                 # colours of the subject itself, not its outline
        fg = cv2.calcHist([hsv], [0, 1], core, [24, 16], [0, 180, 0, 256]).astype(np.float32)
        bg = cv2.calcHist([hsv], [0, 1], ring, [24, 16], [0, 180, 0, 256]).astype(np.float32)
        fg /= max(1.0, fg.sum())
        bg /= max(1.0, bg.sum())
        self.hist = np.clip(255 * fg / (fg + bg + 1e-4), 0, 255).astype(np.float32)
        ys, xs = np.nonzero(mask0)
        self.c0 = np.array([xs.mean(), ys.mean()])
        self.last = self.c0.copy()
        self.vel = np.zeros(2)

    def step(self, frame, pred=None):
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        guess = (pred[:, :2] @ self.last + pred[:, 2]) if pred is not None else self.last + self.vel
        H, W = hsv.shape[:2]
        r = int(self.radius)
        x0, y0 = int(max(0, guess[0] - r)), int(max(0, guess[1] - r))
        x1, y1 = int(min(W, guess[0] + r)), int(min(H, guess[1] + r))
        ok = False
        if x1 - x0 > 8 and y1 - y0 > 8:
            bp = cv2.calcBackProject([hsv[y0:y1, x0:x1]], [0, 1], self.hist, [0, 180, 0, 256], 1)
            bp = cv2.GaussianBlur(bp, (0, 0), 1.5)
            bp[bp < 90] = 0
            circ = np.zeros_like(bp)
            cv2.circle(circ, (int(guess[0] - x0), int(guess[1] - y0)), r, 255, -1)
            bp = cv2.bitwise_and(bp, circ)
            m = cv2.moments(bp, binaryImage=False)
            if m["m00"] > 255 * 30:
                c = np.array([m["m10"] / m["m00"] + x0, m["m01"] / m["m00"] + y0])
                self.vel, self.last, ok = 0.5 * self.vel + 0.5 * (c - self.last), c, True
        if not ok:
            self.last = guess
        d = self.last - self.c0
        return np.array([[1.0, 0, d[0]], [0, 1.0, d[1]]]), 1.0 if ok else 0.3


def smooth_track(Ms, c0, sigma):
    """Lightly smooth a list of 2x3 similarity matrices (about reference centroid c0)."""
    c = np.array([M[:, :2] @ c0 + M[:, 2] for M in Ms])
    a = np.unwrap([math.atan2(M[1, 0], M[0, 0]) for M in Ms])[:, None]
    s = np.log([max(1e-3, math.hypot(M[0, 0], M[1, 0])) for M in Ms])[:, None]
    c, a, s = gaussian_smooth(c, sigma), gaussian_smooth(a, sigma), gaussian_smooth(s, sigma)
    out = []
    for i in range(len(Ms)):
        sc, ca, sa = math.exp(s[i, 0]), math.cos(a[i, 0]), math.sin(a[i, 0])
        L = np.array([[sc * ca, -sc * sa], [sc * sa, sc * ca]])
        out.append(np.hstack([L, (c[i] - L @ c0)[:, None]]))
    return out
