"""Remove background (7.0): one click, a cut-out PNG with a clean, soft edge.

Model: IS-Net "general use" (DIS, Qin et al.; Apache-2.0), the ONNX export from the rembg project's releases
(github.com/danielgatis/rembg, Apache-2.0). 178 MB, downloaded once on first use into the per-user model folder,
then fully offline. It runs at 1024 x 1024; the matte is lifted back to full resolution and its edge is refined
against the photo itself, so hair and fine edges follow the picture instead of the low-res mask."""
import os
import threading
import urllib.request

import cv2
import numpy as np

NAME = "isnet-general-use.onnx"
URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/" + NAME
SIZE_MB = 178
_lock = threading.Lock()
_sess = None


def path():
    from .neural_fill import model_dir
    bundled = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "models", NAME)
    return bundled if os.path.isfile(bundled) else os.path.join(model_dir(), NAME)


def available():
    return os.path.isfile(path())


def download(progress=None, cancel=None):
    p = path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".part"

    def hook(n, bs, total):
        if cancel is not None and cancel():
            raise InterruptedError
        if progress and total > 0:
            progress(min(1.0, n * bs / total))
    urllib.request.urlretrieve(URL, tmp, hook)
    from . import netsafe
    netsafe.check_pinned(tmp, NAME)                       # refuse a model that is not the one Steady was tested with
    os.replace(tmp, p)


def _session():
    global _sess
    with _lock:
        if _sess is None:
            import onnxruntime as ort
            provs = [x for x in ("DmlExecutionProvider", "CoreMLExecutionProvider", "CPUExecutionProvider")
                     if x in ort.get_available_providers()]
            _sess = ort.InferenceSession(path(), providers=provs or ["CPUExecutionProvider"])
    return _sess


def alpha(img_bgr):
    """Foreground matte 0..1 (float32, same size as the photo)."""
    h, w = img_bgr.shape[:2]
    s = _session()
    x = cv2.resize(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB), (1024, 1024), interpolation=cv2.INTER_AREA)
    x = x.astype(np.float32) / 255.0
    x = (x - 0.5) / 1.0                                   # IS-Net: mean 0.5, std 1.0 (as rembg feeds it)
    inp = x.transpose(2, 0, 1)[None]
    out = s.run(None, {s.get_inputs()[0].name: inp})[0][0, 0]
    lo, hi = float(out.min()), float(out.max())
    a = (out - lo) / max(1e-6, hi - lo)
    a = cv2.resize(a.astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
    return refine(img_bgr, np.clip(a, 0, 1))


def refine(img_bgr, a, r=None):
    """Make the matte decisive (the model hedges in dark or busy areas), then let only its outline follow the photo's
    own edges at full resolution with a guided filter (He et al.) - hair and fine edges, without thinning the
    inside of the subject."""
    h, w = a.shape
    r = r or max(2, int(round(min(h, w) / 300)))
    t = np.clip((a - 0.3) / 0.4, 0, 1)
    hard = t * t * (3 - 2 * t)                                          # smoothstep 0.3 .. 0.7
    I = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
    eps = 2e-3
    box = lambda m: cv2.boxFilter(m, -1, (2 * r + 1, 2 * r + 1))       # noqa: E731
    mI, mp = box(I), box(hard)
    cov = box(I * hard) - mI * mp
    var = box(I * I) - mI * mI
    A = cov / (var + eps)
    b = mp - A * mI
    q = np.clip(box(A) * I + box(b), 0, 1)
    k = np.ones((2 * r + 1, 2 * r + 1), np.uint8)
    m8 = (hard > 0.5).astype(np.uint8)
    edge = (cv2.dilate(m8, k) - cv2.erode(m8, k)) > 0                  # a thin band along the outline
    edge = cv2.GaussianBlur(edge.astype(np.float32), (0, 0), r)
    out = hard * (1 - edge) + q * edge
    return np.clip(out, 0, 1).astype(np.float32)


def cutout(img_bgr, a=None):
    """BGRA image with the background transparent."""
    a = alpha(img_bgr) if a is None else a
    return np.dstack([img_bgr, np.clip(a * 255 + 0.5, 0, 255).astype(np.uint8)])
