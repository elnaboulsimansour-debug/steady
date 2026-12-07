"""Click-to-select: Segment Anything (SAM ViT-B, int8 ONNX) - click an object, get its mask.

The model is two files in the per-user model folder (downloaded by Setup, or on first use):
  vit_b-encoder-quant.onnx   ~100 MB  runs once per photo (~2-4 s on a laptop CPU, faster on DirectML)
  vit_b-decoder-quant.onnx     ~9 MB  runs per click (~30 ms)

Positive clicks add, negative (Alt-) clicks remove. When the model is absent, a classical fallback
(colour flood + GrabCut, refined with a guided filter) still gives a usable mask.
Source of the ONNX exports: github.com/danielgatis/rembg releases (Apache-2.0); SAM by Meta AI (Apache-2.0)."""
import os
import threading
import urllib.request

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _dir():
    """Same per-user model folder as LaMa (Setup downloads there); a copy under assets/models/sam also works."""
    from .neural_fill import model_dir
    d = model_dir()
    bundled = os.path.join(ROOT, "assets", "models", "sam")
    if not os.path.isfile(os.path.join(d, "vit_b-encoder-quant.onnx")) and os.path.isfile(os.path.join(bundled, "vit_b-encoder-quant.onnx")):
        return bundled
    return d


DIR = _dir()
ENC = os.path.join(DIR, "vit_b-encoder-quant.onnx")
DEC = os.path.join(DIR, "vit_b-decoder-quant.onnx")
URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/"
MEAN = np.float32([123.675, 116.28, 103.53])
STD = np.float32([58.395, 57.12, 57.375])

_lock = threading.Lock()
_slock = threading.Lock()          # one session per model, even when two threads ask at once
_run_lock = threading.Lock()       # one encoder run at a time (each run needs ~1 GB of working memory)
_sess = {}
_emb_cache = {}


def available():
    return os.path.isfile(ENC) and os.path.isfile(DEC)


def download(progress=None):
    """Fetch the two model files (Setup does this; the app calls it if they are missing)."""
    os.makedirs(DIR, exist_ok=True)
    for path in (DEC, ENC):
        if os.path.isfile(path):
            continue
        tmp = path + ".part"

        def hook(n, bs, total, name=os.path.basename(path)):
            if progress and total > 0:
                progress(name, min(1.0, n * bs / total))
        urllib.request.urlretrieve(URL + os.path.basename(path), tmp, hook)
        from . import netsafe
        netsafe.check_pinned(tmp, os.path.basename(path))
        os.replace(tmp, path)


def _session(path):
    with _slock:
        if path not in _sess:
            import onnxruntime as ort
            prov = [p for p in ("DmlExecutionProvider", "CoreMLExecutionProvider", "CUDAExecutionProvider")
                    if p in ort.get_available_providers()]
            so = ort.SessionOptions()
            so.enable_cpu_mem_arena = False          # give the working memory back after each run
            _sess[path] = ort.InferenceSession(path, so, providers=prov + ["CPUExecutionProvider"])
        return _sess[path]


def _key(img):
    return (img.shape, hash(img[::17, ::13].tobytes()))


def is_embedded(img_bgr):
    with _lock:
        return _key(img_bgr) in _emb_cache


def embed(img_bgr):
    """Image embedding (cached per picture). Slow part - call it in the background when a photo opens."""
    k = _key(img_bgr)
    with _lock:
        if k in _emb_cache:
            return _emb_cache[k]
    with _run_lock:
        with _lock:                                   # another thread may have embedded it while we waited
            if k in _emb_cache:
                return _emb_cache[k]
        return _embed(img_bgr, k)


def _embed(img_bgr, k):
    h, w = img_bgr.shape[:2]
    s = 1024.0 / max(h, w)
    nh, nw = int(round(h * s)), int(round(w * s))
    rgb = cv2.cvtColor(cv2.resize(img_bgr, (nw, nh), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB).astype(np.float32)
    x = np.zeros((1024, 1024, 3), np.float32)
    x[:nh, :nw] = (rgb - MEAN) / STD
    emb = _session(ENC).run(None, {"x": x.transpose(2, 0, 1)[None]})[0]
    with _lock:
        if len(_emb_cache) > 3:
            _emb_cache.pop(next(iter(_emb_cache)))
        _emb_cache[k] = (emb, s)
    return emb, s


def select(img_bgr, points):
    """points: [(nx, ny, positive)] normalised. Returns float32 alpha (h, w) in 0..1, soft-edged."""
    if not points:
        return np.zeros(img_bgr.shape[:2], np.float32)
    if available():
        try:
            return _select_sam(img_bgr, points)
        except Exception:
            pass
    return _select_classic(img_bgr, points)


def _select_sam(img, points):
    h, w = img.shape[:2]
    emb, s = embed(img)
    pc = np.float32([[[x * w * s, y * h * s] for x, y, _p in points] + [[0.0, 0.0]]])
    pl = np.float32([[1.0 if p else 0.0 for _x, _y, p in points] + [-1.0]])
    _masks, iou, low = _session(DEC).run(None, {
        "image_embeddings": emb, "point_coords": pc, "point_labels": pl,
        "mask_input": np.zeros((1, 1, 256, 256), np.float32), "has_mask_input": np.zeros(1, np.float32),
        "orig_im_size": np.float32([h, w])})
    # Post-process the 256x256 logits ourselves: up to the 1024 padded square, crop the padding, then to the
    # photo's size. (This export's built-in resize is offset - masks landed up and left of what was clicked.)
    lr = low[0, int(np.argmax(iou[0]))] if low.shape[1] > 1 else low[0, 0]
    up = cv2.resize(lr.astype(np.float32), (1024, 1024), interpolation=cv2.INTER_LINEAR)
    nh, nw = int(round(h * s)), int(round(w * s))
    logits = cv2.resize(up[:nh, :nw], (w, h), interpolation=cv2.INTER_LINEAR)
    a = 1.0 / (1.0 + np.exp(-np.clip(logits, -30, 30)))           # logits -> soft probability
    return _refine(img, a.astype(np.float32))


def _select_classic(img, points):
    """No model: flood from each positive click in Lab, GrabCut around it, keep what touches the clicks."""
    h, w = img.shape[:2]
    sc = min(1.0, 640.0 / max(h, w))
    sm = cv2.resize(img, (int(w * sc), int(h * sc)), interpolation=cv2.INTER_AREA) if sc < 1 else img.copy()
    sh, sw = sm.shape[:2]
    lab = cv2.cvtColor(sm, cv2.COLOR_BGR2LAB)
    gc = np.full((sh, sw), cv2.GC_PR_BGD, np.uint8)
    seeds = []
    for x, y, pos in points:
        px, py = int(x * (sw - 1)), int(y * (sh - 1))
        if not pos:
            cv2.circle(gc, (px, py), 6, cv2.GC_BGD, -1)
            continue
        ff = np.zeros((sh + 2, sw + 2), np.uint8)
        cv2.floodFill(lab.copy(), ff, (px, py), 0, (9, 7, 7), (9, 7, 7), cv2.FLOODFILL_MASK_ONLY | (255 << 8) | 8)
        region = ff[1:-1, 1:-1] > 0
        gc[region] = cv2.GC_PR_FGD
        cv2.circle(gc, (px, py), 5, cv2.GC_FGD, -1)
        seeds.append((px, py))
    if not seeds:
        return np.zeros((h, w), np.float32)
    ys, xs = np.nonzero(gc == cv2.GC_PR_FGD)
    x0, x1 = max(0, xs.min() - sw // 10), min(sw, xs.max() + sw // 10)
    y0, y1 = max(0, ys.min() - sh // 10), min(sh, ys.max() + sh // 10)
    gc[:y0, :] = cv2.GC_BGD
    gc[y1:, :] = cv2.GC_BGD
    gc[:, :x0] = cv2.GC_BGD
    gc[:, x1:] = cv2.GC_BGD
    bg, fg = np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64)
    try:
        cv2.grabCut(sm, gc, None, bg, fg, 5, cv2.GC_INIT_WITH_MASK)
    except cv2.error:
        pass
    m = np.isin(gc, (cv2.GC_FGD, cv2.GC_PR_FGD)).astype(np.uint8)
    n, lab_cc = cv2.connectedComponents(m)
    keep = np.zeros_like(m)
    for px, py in seeds:
        if lab_cc[py, px] > 0:
            keep[lab_cc == lab_cc[py, px]] = 1
    a = cv2.resize(keep.astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR)
    return _refine(img, a)


def _refine(img, a):
    """Edge-aware softening: the mask follows hair and soft edges of the real picture."""
    try:
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
        r = max(2, int(min(img.shape[:2]) / 300))
        out = cv2.ximgproc.guidedFilter(g, a.astype(np.float32), r, 1e-4)
        if not np.isfinite(out).all():
            raise ValueError("guided filter produced NaN")
        return np.clip(out, 0, 1).astype(np.float32)
    except Exception:
        return cv2.GaussianBlur(a, (0, 0), 1.0)
