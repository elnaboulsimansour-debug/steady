"""Clone Vibe: transfer the atmosphere of ANY reference image onto footage.

Reference is decomposed into
  * ILLUMINATION GEOMETRY - an edge-preserving base layer of lightness (tone/contrast/shadow curve, matched by CDF)
                            + its low-frequency light layout (e.g. bright top-left, dark vignette)
  * CHROMINANCE           - a k-means palette in Lab a/b, matched to the footage palette (Hungarian assignment) and
                            applied as a smooth, soft-weighted colour shift
Footage keeps its own fine detail (detail layer = L - base). A lightweight skin mask (YCrCb + HSV gamut, softened)
shields people from unnatural hue shifts. Statistics are fitted once on sample frames, so there is no flicker.
"""
import cv2
import numpy as np
from scipy import ndimage, optimize
from scipy.cluster.vq import kmeans2

K = 6
_LG = np.linspace(0, 100, 256, dtype=np.float32)


def _lab(bgr):
    return cv2.cvtColor(bgr.astype(np.float32) / 255.0, cv2.COLOR_BGR2LAB)


def _unlab(lab):
    return np.clip(cv2.cvtColor(lab, cv2.COLOR_LAB2BGR) * 255.0 + 0.5, 0, 255).astype(np.uint8)


def _decompose(L):
    """Edge-preserving split: base (illumination) + detail (texture)."""
    r = max(6, int(0.02 * min(L.shape)))
    n = (L / 100.0).astype(np.float32)
    if hasattr(cv2, "ximgproc"):
        base = cv2.ximgproc.guidedFilter(n, n, r, 0.01) * 100.0
    else:
        base = cv2.bilateralFilter(n, 0, 0.1, r) * 100.0
    return base.astype(np.float32), (L - base).astype(np.float32)


def _cdf(base):
    h, _ = np.histogram(np.clip(base, 0, 100), bins=256, range=(0, 100))
    c = np.cumsum(ndimage.gaussian_filter1d(h.astype(np.float64), 2.0))
    return (c / max(1e-9, c[-1])).astype(np.float32)


def _palette(labs, k=K, seed=1):
    ab = np.concatenate([l[..., 1:].reshape(-1, 2)[:: max(1, l.shape[0] * l.shape[1] // 4000)] for l in labs]).astype(np.float64)
    Ls = np.concatenate([l[..., 0].reshape(-1)[:: max(1, l.shape[0] * l.shape[1] // 4000)] for l in labs])
    k = min(k, len(ab))
    cen, lab_ = kmeans2(ab, k, minit="++", seed=seed)
    w = np.bincount(lab_, minlength=k) / len(lab_)
    mL = np.array([Ls[lab_ == i].mean() if (lab_ == i).any() else 50.0 for i in range(k)])
    return cen.astype(np.float32), w, mL


def skin_mask(bgr):
    """Soft 0..1 probability that a pixel is human skin (colour gamut + saturation/hue gates, smoothed)."""
    ycc = cv2.cvtColor(bgr, cv2.COLOR_BGR2YCrCb).astype(np.float32)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    cr, cb = ycc[..., 1], ycc[..., 2]
    m = np.exp(-0.5 * (((cr - 153) / 14.0) ** 2 + ((cb - 108) / 12.0) ** 2))
    gate = ((hsv[..., 0] <= 25) | (hsv[..., 0] >= 172)) & (hsv[..., 1] >= 25) & (hsv[..., 1] <= 205) & (ycc[..., 0] > 45)
    m = m * gate
    m = cv2.GaussianBlur(m.astype(np.float32), (0, 0), max(2.0, 0.006 * max(bgr.shape[:2])))
    return np.clip((m - 0.22) / 0.5, 0, 1)


class Look:
    def __init__(self, ref_bgr, strength=0.85, geometry=0.5, skin=0.85, detail=1.0):
        self.strength, self.geometry, self.skin, self.detail = strength, geometry, skin, detail
        h, w = ref_bgr.shape[:2]
        sc = min(1.0, 720 / max(h, w))
        ref = cv2.resize(ref_bgr, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA) if sc < 1 else ref_bgr
        lab = _lab(ref)
        base, _ = _decompose(lab[..., 0])
        self.cdf_r = _cdf(base)
        self.pal_r, self.w_r, self.L_r = _palette([lab])
        g = cv2.GaussianBlur(base, (0, 0), 0.12 * max(base.shape))                 # light layout of the reference
        self.field = cv2.resize((g / max(1e-3, float(g.mean()))), (64, 36), interpolation=cv2.INTER_AREA)
        ch = np.hypot(lab[..., 1], lab[..., 2])
        self.chroma_r = float(ch.mean())
        self.fitted = False

    # ---------------------------------------------------------------- fit
    def fit(self, frames):
        labs = [_lab(f) for f in frames]
        bases = [_decompose(l[..., 0])[0] for l in labs]
        cdf_t = np.mean([_cdf(b) for b in bases], axis=0)
        self.lut = np.interp(cdf_t, self.cdf_r, _LG).astype(np.float32)           # target base -> reference base
        self.pal_t, self.w_t, self.L_t = _palette(labs)
        cost = ((self.pal_t[:, None, :] - self.pal_r[None, :, :]) ** 2).sum(-1) + 0.12 * (self.L_t[:, None] - self.L_r[None, :]) ** 2
        ri, ci = optimize.linear_sum_assignment(cost)
        self.delta = np.zeros((len(self.pal_t), 2), np.float32)
        self.delta[ri] = self.pal_r[ci] - self.pal_t[ri]
        self.chroma_gain = float(np.clip(self.chroma_r / max(1e-3, np.mean([np.hypot(l[..., 1], l[..., 2]).mean() for l in labs])), 0.6, 1.6))
        self.fitted = True

    # --------------------------------------------------------------- apply
    def apply(self, bgr, strength=None):
        s = self.strength if strength is None else strength
        if not self.fitted:
            self.fit([bgr])
        lab = _lab(bgr)
        L, ab = lab[..., 0], lab[..., 1:]
        base, detail = _decompose(L)
        base_m = np.interp(base, _LG, self.lut).astype(np.float32)
        b1 = base + s * (base_m - base)
        fld = cv2.resize(self.field, (L.shape[1], L.shape[0]), interpolation=cv2.INTER_LINEAR)
        b1 = b1 * np.clip(1 + self.geometry * s * 0.45 * (fld - 1), 0.7, 1.3)           # light geometry of the reference
        L1 = np.clip(b1 + detail * self.detail, 0, 100)
        flat = ab.reshape(-1, 2)
        d2 = ((flat[:, None, :] - self.pal_t[None, :, :]) ** 2).sum(-1)
        w = np.exp(-d2 / (2 * 14.0 ** 2)) + 1e-6
        w /= w.sum(1, keepdims=True)
        ab1 = ab + s * (w @ self.delta).reshape(ab.shape)                                # palette transfer
        ab1 = ab1 * (1 + (self.chroma_gain - 1) * 0.5 * s)
        if self.skin > 0:
            m = skin_mask(bgr)[..., None] * self.skin
            L1 = L + (L1 - L) * (1 - 0.5 * m[..., 0])
            ab1 = ab + (ab1 - ab) * (1 - 0.9 * m)                                       # protect people
        return _unlab(np.dstack([L1, ab1]).astype(np.float32))


def hue_deg(bgr, mask):
    lab = _lab(bgr)
    a, b = lab[..., 1][mask].mean(), lab[..., 2][mask].mean()
    return float(np.degrees(np.arctan2(b, a)))
