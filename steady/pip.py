"""Picture in picture: a second video or a picture in a box over the clip (a face cam, a product shot, a screen).

settings dict (clip setting "pip"): on, path, corner ("tr" | "tl" | "br" | "bl" | "centre"), size 10..70 (% of the
frame width), margin 0..15 (%), round 0..50 (% of the box's short side), border (bool), shadow (bool),
chroma (bool: key the inset's green screen too, with the clip's green-screen settings or the defaults),
start 0.. (seconds into the inset when the clip starts)."""
import os

import cv2
import numpy as np

from . import chroma as CK

DEFAULT = dict(on=False, path="", corner="br", size=30, margin=4, round=12, border=True, shadow=True, chroma=False,
               start=0.0)
CORNERS = ("tr", "tl", "br", "bl", "centre")
VIDEO_EXT = (".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi")

_img = {}


def _still(path):
    if path not in _img:
        if len(_img) > 6:
            _img.clear()
        _img[path] = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_UNCHANGED)
    return _img[path]


def source(s, t):
    p = s.get("path") or ""
    if not p or not os.path.isfile(p):
        return None
    if p.lower().endswith(VIDEO_EXT):
        return CK._video_frame(p, max(0.0, float(s.get("start", 0)) + t))
    return _still(p)


def box(w, h, s, iw, ih):
    """Where the inset goes: x, y, width, height."""
    bw = max(16, int(w * max(10, min(70, s["size"])) / 100))
    bh = max(16, int(bw * ih / max(1, iw)))
    if bh > h * 0.9:
        bh = int(h * 0.9)
        bw = int(bh * iw / max(1, ih))
    m = int(w * max(0, min(15, s["margin"])) / 100)
    c = s.get("corner", "br")
    x = {"tl": m, "bl": m, "tr": w - bw - m, "br": w - bw - m}.get(c, (w - bw) // 2)
    y = {"tl": m, "tr": m, "bl": h - bh - m, "br": h - bh - m}.get(c, (h - bh) // 2)
    return x, y, bw, bh


def _rounded(bw, bh, r):
    a = np.zeros((bh, bw), np.uint8)
    r = int(max(0, min(r, min(bw, bh) // 2)))
    if r == 0:
        a[:] = 255
        return a
    cv2.rectangle(a, (r, 0), (bw - 1 - r, bh - 1), 255, -1)
    cv2.rectangle(a, (0, r), (bw - 1, bh - 1 - r), 255, -1)
    for cx, cy in ((r, r), (bw - 1 - r, r), (r, bh - 1 - r), (bw - 1 - r, bh - 1 - r)):
        cv2.circle(a, (cx, cy), r, 255, -1, cv2.LINE_AA)
    return a


def apply(bgr, s, t=0.0, chroma_settings=None):
    s = dict(DEFAULT, **(s or {}))
    if not s.get("on"):
        return bgr
    im = source(s, t)
    if im is None:
        return bgr
    h, w = bgr.shape[:2]
    alpha_src = None
    if im.ndim == 2:
        im = cv2.cvtColor(im, cv2.COLOR_GRAY2BGR)
    elif im.shape[2] == 4:
        alpha_src, im = im[..., 3], im[..., :3]
    x, y, bw, bh = box(w, h, s, im.shape[1], im.shape[0])
    ins = cv2.resize(im, (bw, bh), interpolation=cv2.INTER_AREA)
    a = _rounded(bw, bh, int(min(bw, bh) * s["round"] / 100)).astype(np.float32) / 255
    if alpha_src is not None:
        a *= cv2.resize(alpha_src, (bw, bh), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
    if s.get("chroma"):
        cs = dict(CK.DEFAULT, **(chroma_settings or {}))
        m, key = CK.matte(ins, cs)
        ins = CK.despill(ins, cs, key)
        a *= m
    out = bgr.astype(np.float32)
    x0, y0, x1, y1 = max(0, x), max(0, y), min(w, x + bw), min(h, y + bh)
    if x1 <= x0 or y1 <= y0:
        return bgr
    if s.get("shadow") and not s.get("chroma"):
        sh = np.zeros((h, w), np.float32)
        off = max(2, w // 300)
        sh[y0 + off:min(h, y1 + off), x0 + off:min(w, x1 + off)] = a[: min(h, y1 + off) - y0 - off, : min(w, x1 + off) - x0 - off]
        sh = cv2.GaussianBlur(sh, (0, 0), max(2, w / 160)) * 0.45
        out *= (1 - sh[..., None])
    sub_a = a[y0 - y:y1 - y, x0 - x:x1 - x][..., None]
    sub_i = ins[y0 - y:y1 - y, x0 - x:x1 - x].astype(np.float32)
    region = out[y0:y1, x0:x1]
    out[y0:y1, x0:x1] = region * (1 - sub_a) + sub_i * sub_a
    if s.get("border") and not s.get("chroma"):
        solid = (a > 0.5).astype(np.uint8)
        ring = solid - cv2.erode(solid, np.ones((3, 3), np.uint8), iterations=max(1, w // 640))
        ring = cv2.GaussianBlur(ring.astype(np.float32), (3, 3), 0)[y0 - y:y1 - y, x0 - x:x1 - x][..., None]
        out[y0:y1, x0:x1] = out[y0:y1, x0:x1] * (1 - ring * 0.85) + 255 * ring * 0.85
    return np.clip(out, 0, 255).astype(np.uint8)
