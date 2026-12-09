"""Green screen (chroma key), the way film keyers do it, on this computer.

  1. Key colour: picked automatically from the frame's border (the screen is almost always at the edges), or set.
  2. Matte: distance from the key in the colour-only CbCr plane, so shadows and bright patches on the screen key
     the same; a soft band between 'Strength' and 'Strength + Softness' gives clean semi-transparent edges.
  3. Edge detail: a guided filter (He et al.) refines the matte with the picture itself as the guide, so hair and
     motion blur keep their real shape instead of a blocky cut. Then tiny specks are cleaned.
  4. Spill: the key colour reflected on the subject (green on skin, hair, edges) is pulled out in the CbCr plane,
     only along the key's direction, so other colours stay true.
  5. Light wrap: a little of the new background's light on the subject's edges, so it sits in the scene.
  6. Behind: a colour, a picture, a blurred copy of the clip, or a second video.

settings dict (clip setting "chroma"): on, key ("" = auto, or "#rrggbb"), strength 0..100, soft 0..100,
spill 0..100, detail 0..100, wrap 0..100, behind ("colour" | "image" | "blur" | "video"), colour, image."""
import os

import cv2
import numpy as np

DEFAULT = dict(on=False, key="", strength=40, soft=30, spill=70, detail=60, wrap=20, behind="colour", colour="#1f2a36",
               image="")


def _cbcr(bgr):
    ycc = cv2.cvtColor(bgr, cv2.COLOR_BGR2YCrCb).astype(np.float32)
    return ycc[..., 0], ycc[..., 2] - 128.0, ycc[..., 1] - 128.0          # Y, Cb, Cr (centred)


def hex_bgr(h):
    h = (h or "#00b140").lstrip("#")
    try:
        return int(h[4:6], 16), int(h[2:4], 16), int(h[0:2], 16)
    except ValueError:
        return 64, 177, 0


def auto_key(bgr):
    """The screen colour: the median of the most saturated pixels along the frame's border."""
    h, w = bgr.shape[:2]
    b = max(4, int(min(h, w) * 0.06))
    edge = np.concatenate([bgr[:b].reshape(-1, 3), bgr[-b:].reshape(-1, 3), bgr[:, :b].reshape(-1, 3), bgr[:, -b:].reshape(-1, 3)])
    hsv = cv2.cvtColor(edge.reshape(-1, 1, 3), cv2.COLOR_BGR2HSV).reshape(-1, 3)
    sat = hsv[:, 1].astype(np.float32) * (hsv[:, 2] > 40)
    pick = edge[sat >= np.percentile(sat, 60)]
    if len(pick) < 10:
        return (64, 177, 0)
    return tuple(int(x) for x in np.median(pick, axis=0))


def _guided(guide, src, r, eps):
    try:
        return cv2.ximgproc.guidedFilter(guide, src, r, eps)
    except Exception:                                      # opencv without contrib: a box-filter guided filter
        g = cv2.cvtColor(guide, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255 if guide.ndim == 3 else guide
        k = (2 * r + 1, 2 * r + 1)
        mg, ms = cv2.blur(g, k), cv2.blur(src, k)
        cov = cv2.blur(g * src, k) - mg * ms
        var = cv2.blur(g * g, k) - mg * mg
        a = cov / (var + eps)
        b = ms - a * mg
        return cv2.blur(a, k) * g + cv2.blur(b, k)


def matte(bgr, s, key_bgr=None):
    """Alpha (float32 0..1, 1 = keep) and the key used."""
    s = dict(DEFAULT, **(s or {}))
    key = key_bgr or (hex_bgr(s["key"]) if s.get("key") else auto_key(bgr))
    _y, cb, cr = _cbcr(bgr)
    _ky, kcb, kcr = _cbcr(np.uint8([[key]]))
    kcb, kcr = float(kcb[0, 0]), float(kcr[0, 0])
    kn = max(1e-3, np.hypot(kcb, kcr))
    # distance in chroma; how far a pixel is from the key, in units of the key's own saturation
    d = np.hypot(cb - kcb, cr - kcr) / kn
    t1 = 0.15 + s["strength"] / 100 * 0.6
    t2 = t1 + 0.05 + s["soft"] / 100 * 0.6
    a = np.clip((d - t1) / (t2 - t1), 0, 1).astype(np.float32)
    if s["detail"] > 0:
        h, w = a.shape
        r = max(2, int(round(min(h, w) / 360 * (2 + s["detail"] / 100 * 6))))
        a = np.clip(_guided(bgr, a, r, 1e-4 + (1 - s["detail"] / 100) * 1e-2), 0, 1)
    a[a < 0.02] = 0
    a[a > 0.98] = 1
    if min(a.shape) > 32:                                  # specks: a tiny open/close on the solid parts only
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        solid = cv2.morphologyEx((a > 0.5).astype(np.uint8), cv2.MORPH_OPEN, k)
        solid = cv2.morphologyEx(solid, cv2.MORPH_CLOSE, k)
        a = np.where((a > 0.02) & (a < 0.98), a, solid.astype(np.float32))
    return a, key


def despill(bgr, s, key):
    """Remove the key colour's reflection: in CbCr, the part of each pixel's colour that points toward the key is
    reduced (never past neutral), the rest is kept."""
    amt = s["spill"] / 100
    if amt <= 0:
        return bgr
    y, cb, cr = _cbcr(bgr)
    _ky, kcb, kcr = _cbcr(np.uint8([[key]]))
    v = np.array([float(kcb[0, 0]), float(kcr[0, 0])])
    v /= max(1e-3, np.linalg.norm(v))
    proj = cb * v[0] + cr * v[1]
    sub = np.maximum(0, proj) * amt
    cb2, cr2 = cb - sub * v[0], cr - sub * v[1]
    ycc = np.dstack([y, cr2 + 128, cb2 + 128])
    return cv2.cvtColor(np.clip(ycc, 0, 255).astype(np.uint8), cv2.COLOR_YCrCb2BGR)


_bg_cache = {}


def background(s, size, src_bgr=None, video_frame=None):
    w, h = size
    mode = s.get("behind", "colour")
    if mode == "blur" and src_bgr is not None:
        sm = cv2.resize(src_bgr, (max(1, w // 8), max(1, h // 8)), interpolation=cv2.INTER_AREA)
        return cv2.resize(cv2.GaussianBlur(sm, (0, 0), 3), (w, h), interpolation=cv2.INTER_LINEAR)
    if mode == "video" and video_frame is not None:
        return _cover(video_frame, w, h)
    if mode in ("image", "video") and s.get("image") and os.path.isfile(s["image"]):
        k = (s["image"], w, h)
        if k not in _bg_cache:
            if s["image"].lower().endswith((".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi")):
                cap = cv2.VideoCapture(s["image"])
                ok_, im = cap.read()
                cap.release()
                im = im if ok_ else None
            else:
                im = cv2.imdecode(np.fromfile(s["image"], np.uint8), cv2.IMREAD_COLOR)
            if im is not None:
                if len(_bg_cache) > 8:
                    _bg_cache.clear()
                _bg_cache[k] = _cover(im, w, h)
        if k in _bg_cache:
            return _bg_cache[k]
    b, g, r = hex_bgr(s.get("colour") or "#1f2a36")
    out = np.empty((h, w, 3), np.uint8)
    out[:] = (b, g, r)
    return out


def _cover(im, w, h):
    ih, iw = im.shape[:2]
    sc = max(w / iw, h / ih)
    r = cv2.resize(im, (max(w, int(iw * sc + 0.5)), max(h, int(ih * sc + 0.5))), interpolation=cv2.INTER_AREA)
    y0, x0 = (r.shape[0] - h) // 2, (r.shape[1] - w) // 2
    return r[y0:y0 + h, x0:x0 + w]


_video = {}


def _video_frame(path, t):
    """Frame of the background video at time t (looped), read forward when possible."""
    st = _video.get(path)
    if st is None:
        cap = cv2.VideoCapture(path)
        fps = cap.get(cv2.CAP_PROP_FPS) or 30
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 1)
        st = _video[path] = dict(cap=cap, fps=fps, n=max(1, n), pos=-1, img=None)
    want = int(t * st["fps"]) % st["n"]
    if want != st["pos"]:
        if want != st["pos"] + 1:
            st["cap"].set(cv2.CAP_PROP_POS_FRAMES, want)
        ok_, img = st["cap"].read()
        if ok_:
            st["img"], st["pos"] = img, want
    return st["img"]


def apply(bgr, s, t=0.0, key_cache=None):
    """The keyed frame over its new background. key_cache: a dict kept per clip so the auto key is found once."""
    s = dict(DEFAULT, **(s or {}))
    key = None
    if not s.get("key"):
        if key_cache is not None and "key" in key_cache:
            key = key_cache["key"]
        else:
            key = auto_key(bgr)
            if key_cache is not None:
                key_cache["key"] = key
    a, key = matte(bgr, s, key)
    fg = despill(bgr, s, key)
    h, w = bgr.shape[:2]
    vf = _video_frame(s["image"], t) if s.get("behind") == "video" and s.get("image") and os.path.isfile(s["image"]) else None
    bg = background(s, (w, h), bgr, vf)
    A = a[..., None]
    out = fg.astype(np.float32) * A + bg.astype(np.float32) * (1 - A)
    if s["wrap"] > 0:                                      # light wrap: the background's light on the edges
        edge = np.clip(1 - cv2.GaussianBlur(a, (0, 0), max(1.0, min(h, w) / 200)), 0, 1) * a
        glow = cv2.GaussianBlur(bg, (0, 0), max(2.0, min(h, w) / 90)).astype(np.float32)
        k = (edge * s["wrap"] / 100 * 0.8)[..., None]
        out = out * (1 - k) + glow * k
    return np.clip(out, 0, 255).astype(np.uint8)
