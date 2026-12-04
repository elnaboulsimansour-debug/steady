"""Remove the background of a video - offline, on this computer.

Running the IS-Net matting network (bgremove.py) on every frame is too slow for a laptop, so Steady runs it on
every third frame only (the "key" frames) and carries the matte to the frames in between with optical flow: each
in-between frame looks back at the key before it and ahead at the key after it, warps both mattes onto itself and
blends them by distance. A guided filter then snaps the edge to that frame's own picture, so hair and fast edges
follow the footage instead of the warped mask. That is roughly three times faster than frame-by-frame matting,
and steadier too (the network's frame-to-frame flicker is averaged out between keys).

The mattes are stored once per clip (uint8, 512 px on the long side) in the cache folder and reused by the preview
and the export. What replaces the background is chosen afterwards and changes instantly: blur, a solid colour
(green for a later chroma key), darken, or a picture."""
import hashlib
import os

import cv2
import numpy as np

SIZE = 512             # long side of the stored mattes
KEY_EVERY = 3
MODES = ("blur", "colour", "dim", "image")


def cache_dir():
    d = os.path.join(os.path.expanduser("~"), ".steady", "cache", "mattes")
    os.makedirs(d, exist_ok=True)
    return d


def matte_path(src):
    try:
        mt = os.path.getmtime(src)
    except OSError:
        mt = 0
    key = hashlib.md5(f"{os.path.abspath(src)}|{mt}|{SIZE}|v1".encode()).hexdigest()[:16]
    return os.path.join(cache_dir(), key + ".npy")


def have(src):
    return os.path.isfile(matte_path(src))


_open = {}


def load(src):
    """The clip's mattes as a read-only memory map (n, h, w) uint8, or None."""
    p = matte_path(src)
    m = _open.get(p)
    if m is None and os.path.isfile(p):
        m = _open[p] = np.load(p, mmap_mode="r")
    return m


def forget(src):
    p = matte_path(src)
    _open.pop(p, None)
    try:
        os.remove(p)
    except OSError:
        pass


def _small(frame):
    h, w = frame.shape[:2]
    s = SIZE / max(h, w)
    return cv2.resize(frame, (max(2, int(round(w * s))), max(2, int(round(h * s)))), interpolation=cv2.INTER_AREA)


def _key_alpha(small):
    from . import bgremove as BG
    return BG.alpha(small)                  # float32 0..1, already edge-refined at this size


def _flow(dis, a_gray, b_gray):
    """Backward flow: for each pixel of b, where it was in a."""
    return dis.calc(b_gray, a_gray, None)


def _warp(alpha, flow):
    h, w = alpha.shape
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    return cv2.remap(alpha, gx + flow[..., 0], gy + flow[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def analyze(src, progress=None, cancel=None, n_hint=0, key_every=KEY_EVERY, read=None):
    """Make the mattes for every frame of src (read from `read` - the light proxy - when given; it has the same
    frames). Returns the path of the stored array."""
    from .bgremove import refine
    cap = cv2.VideoCapture(read or src)
    n = n_hint or int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_FAST)
    out = []
    pending = []                           # in-between frames since the last key: (small, gray)
    last = None                            # (small, gray, alpha) of the last key
    i = 0

    def finish_segment(nxt):
        for k, (sm, gr) in enumerate(pending):
            fa = _warp(last[2], _flow(dis, last[1], gr))
            if nxt is not None:
                fb = _warp(nxt[2], _flow(dis, nxt[1], gr))
                t = (k + 1) / (len(pending) + 1)
                a = fa * (1 - t) + fb * t
            else:
                a = fa
            a = refine(sm, np.clip(a, 0, 1))
            out.append(np.clip(a * 255 + 0.5, 0, 255).astype(np.uint8))
        pending.clear()

    while True:
        ok, f = cap.read()
        if not ok:
            break
        if cancel and cancel():
            cap.release()
            raise InterruptedError
        sm = _small(f)
        gr = cv2.cvtColor(sm, cv2.COLOR_BGR2GRAY)
        if i % key_every == 0:
            a = _key_alpha(sm)
            cur = (sm, gr, a)
            if last is not None:
                finish_segment(cur)
            out.append(np.clip(a * 255 + 0.5, 0, 255).astype(np.uint8))
            last = cur
        else:
            pending.append((sm, gr))
        i += 1
        if progress and i % 2 == 0:
            progress(min(0.99, i / max(1, n)))
    cap.release()
    if pending and last is not None:
        finish_segment(None)
    if not out:
        raise IOError("no frames")
    arr = np.stack(out)
    p = matte_path(src)
    tmp = p + ".part.npy"
    np.save(tmp, arr)
    os.replace(tmp, p)
    _open.pop(p, None)
    if progress:
        progress(1.0)
    return p


def _cover(img, w, h):
    ih, iw = img.shape[:2]
    s = max(w / iw, h / ih)
    r = cv2.resize(img, (max(w, int(round(iw * s))), max(h, int(round(ih * s)))), interpolation=cv2.INTER_AREA)
    y0, x0 = (r.shape[0] - h) // 2, (r.shape[1] - w) // 2
    return r[y0:y0 + h, x0:x0 + w]


_img_cache = {}


def _picture(path, w, h):
    key = (path, w, h)
    im = _img_cache.get(key)
    if im is None:
        from .stills import read_image
        try:
            im = _cover(read_image(path), w, h)
        except Exception:
            im = np.zeros((h, w, 3), np.uint8)
        if len(_img_cache) > 6:
            _img_cache.clear()
        _img_cache[key] = im
    return im


def composite(bgr, matte_u8, mode="blur", amount=70, colour="#00b140", image=""):
    """The frame with its background replaced. matte_u8: this frame's stored matte (any size)."""
    h, w = bgr.shape[:2]
    a = cv2.resize(matte_u8, (w, h), interpolation=cv2.INTER_LINEAR).astype(np.float32) / 255.0
    a = a[..., None]
    f = bgr.astype(np.float32)
    if mode == "blur":
        from .fx import background_blur
        return background_blur(bgr, a[..., 0], amount)
    if mode == "colour":
        c = colour.lstrip("#")
        bg = np.array([int(c[4:6], 16), int(c[2:4], 16), int(c[0:2], 16)], np.float32)[None, None, :]
    elif mode == "dim":
        k = 1.0 - 0.85 * amount / 100.0
        g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)[..., None]
        bg = (f * 0.35 + g * 0.65) * k
    elif mode == "image" and image:
        bg = _picture(image, w, h).astype(np.float32)
    else:
        return bgr
    return np.clip(f * a + bg * (1 - a), 0, 255).astype(np.uint8)


def frame_matte(mattes, i):
    if mattes is None or len(mattes) == 0:
        return None
    return np.asarray(mattes[min(max(0, i), len(mattes) - 1)])
