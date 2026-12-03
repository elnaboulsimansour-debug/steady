"""Pipeline tests: AI upscale export and the big-footage proxy path.  python tests_pipeline.py"""
import os, sys, tempfile, time
import cv2, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from steady.core import Stabilizer
from steady import upscale

def small_clip(path, n=8, w=128, h=72):
    vw = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), 30, (w, h)); rng = np.random.default_rng(1)
    base = cv2.GaussianBlur(rng.integers(0, 255, (h * 2, w * 2, 3), dtype=np.uint8), (0, 0), 2)
    for i in range(n):
        M = np.float32([[1, 0, -i * 2 - rng.normal(0, 1.5)], [0, 1, -rng.normal(0, 1.5)]])
        vw.write(cv2.warpAffine(base, M, (w, h)))
    vw.release()

def test_upscale(d):
    if not upscale.available():
        print("[upscale] SKIPPED (realesrgan-ncnn-py not installed)"); return
    src, out = os.path.join(d, "u.mp4"), os.path.join(d, "u_up.mp4"); small_clip(src)
    s = Stabilizer(src); s.analyze(); s.plan(50, "crop")
    for f in (1.5, 2.0):
        t = time.time(); up = upscale.Upscaler(f, "photo", "cpu")
        s.export(out, upscale=up)
        c = cv2.VideoCapture(out); ok, fr = c.read(); n = 1
        while c.read()[0]: n += 1
        print(f"[upscale x{f}] {s.w}x{s.h} -> {fr.shape[1]}x{fr.shape[0]}, {n} frames, {time.time()-t:.0f}s on CPU (a GPU is far faster)")
        assert fr.shape[1] == up.out_size(s.w, s.h)[0] and n == s.n

def test_proxy(d):
    src = os.path.join(d, "big.mp4")
    from tools.make_demo import make_demo
    make_demo(src, seconds=2.0, car=False)
    big = os.path.join(d, "big2.mp4"); c = cv2.VideoCapture(src); vw = cv2.VideoWriter(big, cv2.VideoWriter_fourcc(*"mp4v"), 30, (1920, 1080))
    while True:
        ok, f = c.read()
        if not ok: break
        vw.write(cv2.resize(f, (1920, 1080)))
    vw.release()
    s = Stabilizer(big); t = time.time(); made = s.make_proxy()
    s.analyze(); p = s.plan(50, "crop")
    cap = cv2.VideoCapture(s.read_path); pw = int(cap.get(3)); pn = int(cap.get(7))
    print(f"[proxy] made={made} proxy {pw}px wide, {pn} frames vs analysed {s.n}; prep+analyse {time.time()-t:.1f}s")
    assert made and pw == 960 and abs(pn - s.n) <= 1
    a, b = s.preview_frame(10, 960, p); assert a.shape[1] == 960 and b.shape == a.shape
    out = os.path.join(d, "big_out.mp4"); s.export(out); r = cv2.VideoCapture(out); print("[proxy] export size", int(r.get(3)), "x", int(r.get(4)))
    assert int(r.get(3)) == 1920

if __name__ == "__main__":
    d = tempfile.mkdtemp(); test_proxy(d); test_upscale(d); print("PIPELINE PASS")
