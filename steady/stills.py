"""Photo support: a still becomes a short clip so the whole editor (grade, masks, titles, Ken-Burns moves,
transitions) works on photos exactly as it does on video - and a photo can still be saved back out as a
full-resolution PNG or JPG through the same colour pipeline."""
import hashlib
import os
import subprocess
import tempfile

import cv2
import numpy as np

IMAGE_EXT = (".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff")
STILL_DUR = 5.0
STILL_FPS = 30
STILL_MAX_W = 1920          # the working clip; the original file is kept for full-res export


def is_image(path):
    return str(path).lower().endswith(IMAGE_EXT)


def read_image(path):
    """Read any supported image (handles non-ASCII paths, which cv2.imread cannot)."""
    try:
        data = np.fromfile(path, dtype=np.uint8)
        img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    except Exception:
        img = None
    if img is None:
        img = cv2.imread(path, cv2.IMREAD_COLOR)
    if img is None:
        raise IOError(f"Cannot read image: {os.path.basename(path)}")
    return img


def write_image(path, bgr, quality=95):
    ext = os.path.splitext(path)[1].lower() or ".png"
    args = [int(cv2.IMWRITE_JPEG_QUALITY), quality] if ext in (".jpg", ".jpeg") else (
        [int(cv2.IMWRITE_PNG_COMPRESSION), 4] if ext == ".png" else (
            [int(cv2.IMWRITE_WEBP_QUALITY), quality] if ext == ".webp" else []))
    ok, buf = cv2.imencode(ext, bgr, args)
    if not ok:
        raise IOError("Could not encode " + ext)
    buf.tofile(path)
    return path


def finish_photo(bgr, opts):
    """Export options: resize to a long edge, output sharpening, text watermark."""
    out = bgr
    long_edge = int(opts.get("long_edge") or 0)
    if long_edge > 0:
        h, w = out.shape[:2]
        if max(h, w) != long_edge:
            s = long_edge / max(h, w)
            out = cv2.resize(out, (max(1, int(round(w * s))), max(1, int(round(h * s)))),
                             interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LANCZOS4)
    sharp = float(opts.get("sharpen") or 0)
    if sharp > 0:
        blur = cv2.GaussianBlur(out, (0, 0), 0.8)
        a = sharp / 100.0 * 1.2
        out = cv2.addWeighted(out, 1 + a, blur, -a, 0)
    wm = (opts.get("watermark") or "").strip()
    if wm:
        out = out.copy()
        h, w = out.shape[:2]
        scale = max(0.5, min(h, w) / 900.0)
        th = max(1, int(scale * 2))
        (tw, tht), _b = cv2.getTextSize(wm, cv2.FONT_HERSHEY_SIMPLEX, scale, th)
        x, y = w - tw - int(18 * scale), h - int(18 * scale)
        over = out.copy()
        cv2.putText(over, wm, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), th + 2, cv2.LINE_AA)
        cv2.putText(over, wm, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), th, cv2.LINE_AA)
        out = cv2.addWeighted(over, 0.75, out, 0.25, 0)
    return out


def cache_dir():
    d = os.path.join(tempfile.gettempdir(), "steady_stills")
    os.makedirs(d, exist_ok=True)
    return d


def still_clip(path, ffmpeg, dur=STILL_DUR, fps=STILL_FPS, max_w=STILL_MAX_W):
    """Make (or reuse) a short silent video that just shows this photo. Returns its path."""
    img = read_image(path)
    h, w = img.shape[:2]
    if w > max_w:
        h, w = int(round(h * max_w / w / 2) * 2), max_w
    w, h = int(round(w / 2) * 2), int(round(h / 2) * 2)
    try:
        sig = f"{os.path.abspath(path)}|{os.path.getmtime(path)}|{w}x{h}|{dur}|{fps}"
    except OSError:
        sig = f"{path}|{w}x{h}|{dur}|{fps}"
    out = os.path.join(cache_dir(), hashlib.sha1(sig.encode()).hexdigest()[:16] + ".mp4")
    if os.path.isfile(out) and os.path.getsize(out) > 1000:
        return out
    tmp_png = out + ".src.png"
    write_image(tmp_png, cv2.resize(img, (w, h), interpolation=cv2.INTER_AREA) if (w, h) != (img.shape[1], img.shape[0]) else img)
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-loop", "1", "-framerate", str(fps), "-i", tmp_png,
           "-t", f"{dur:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
           "-pix_fmt", "yuv420p", "-movflags", "+faststart", out]
    subprocess.run(cmd, check=True, creationflags=(0x08000000 if os.name == "nt" else 0))
    try:
        os.remove(tmp_png)
    except OSError:
        pass
    return out


def render_photo(src_path, settings, texts=None, t=0.0, upscaler=None, opts=None):
    """Full-resolution photo render straight from the original: the whole develop pipeline
    (photo_edit), then the clip's colour grade/mask if any, optional AI upscale, titles, and the
    export options (resize, output sharpening, watermark)."""
    from .grade import Grade, Mask, process
    from .photo import PhotoEdit, develop
    img = read_image(src_path)
    out = img
    pe = settings.get("photo_edit")
    if pe:
        out = develop(out, PhotoEdit.from_dict(pe), scale=1.0)
    g, m = settings.get("grade"), settings.get("mask")
    g = Grade(**g) if isinstance(g, dict) else g
    m = Mask(**m) if isinstance(m, dict) else m
    if g is not None and (g.active() if hasattr(g, "active") else True):
        out = process(out, g, m)
    if upscaler is not None:
        out = upscaler(out)
    if opts:
        out = finish_photo(out, opts)
    if texts:
        from .titles import overlay
        out = overlay(out, texts, t)
    return out
