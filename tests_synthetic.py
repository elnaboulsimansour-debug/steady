"""Synthetic benchmark + unit tests. Run: python tests_synthetic.py"""
import os, sys, tempfile, math
import cv2, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from steady.core import Stabilizer, FrameSource, gaussian_smooth, rs_correct

W, H = 640, 360

class World:
    def __init__(self, seed=1):
        rng = np.random.default_rng(seed)
        big = np.zeros((H * 3, W * 3, 3), np.uint8)
        for _ in range(900):
            c = tuple(int(v) for v in rng.integers(30, 220, 3))
            p = (int(rng.integers(0, W * 3)), int(rng.integers(0, H * 3)))
            if rng.random() < .5: cv2.circle(big, p, int(rng.integers(3, 30)), c, -1)
            else: cv2.rectangle(big, p, (p[0] + int(rng.integers(5, 60)), p[1] + int(rng.integers(5, 60))), c, -1)
        self.img = cv2.GaussianBlur(big, (0, 0), 1.2)
    def view(self, cx, cy, a):
        M = cv2.getRotationMatrix2D((cx, cy), math.degrees(a), 1.0)
        M[0, 2] += W / 2 - cx; M[1, 2] += H / 2 - cy
        return cv2.warpAffine(self.img, M, (W, H), flags=cv2.INTER_LINEAR), M

def poses(n, seed=1):
    rng = np.random.default_rng(seed + 100)
    jx = jy = ja = 0.0; out = []
    for i in range(n):
        jx = .6 * jx + rng.normal(0, 6); jy = .6 * jy + rng.normal(0, 6); ja = .6 * ja + rng.normal(0, .012)
        out.append((W * 1.5 + i * 1.5 + jx, H * 1.5 + jy, ja))
    return np.array(out)

def _sprite(seed=7, r=24):
    """Subject with structured texture (blobs/stripes) like clothing or a car; magenta ring marks the true centre."""
    rng = np.random.default_rng(seed)
    n = 2 * r + 8
    tex = np.full((n, n, 3), 120, np.uint8)
    for _ in range(14):
        c = tuple(int(v) for v in rng.integers(20, 255, 3)); p = tuple(int(v) for v in rng.integers(4, n - 4, 2))
        if rng.random() < .5: cv2.circle(tex, p, int(rng.integers(3, 9)), c, -1)
        else: cv2.rectangle(tex, p, (p[0] + int(rng.integers(4, 14)), p[1] + int(rng.integers(3, 8))), c, -1)
    tex = cv2.GaussianBlur(tex, (0, 0), 0.9)
    m = np.zeros((n, n), np.uint8); cv2.circle(m, (n // 2, n // 2), r, 255, -1)
    cv2.circle(tex, (n // 2, n // 2), r, (255, 0, 255), 3)          # magenta ring = ground-truth marker
    return tex, m

GT = {}   # path -> exact subject centre per frame (screen px)

def make_shaky(path, n=150, subject=False, world=None, flat=False):
    """subject: False | True (textured sprite, rotating) ; flat=True -> plain magenta disk."""
    world = world or World()
    P = poses(n)
    sp, spm = _sprite()
    vw = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), 30, (W, H))
    G = []
    for i, (cx, cy, a) in enumerate(P):
        f, M = world.view(cx, cy, a)
        if subject:
            wp = np.array([W * 1.5 - 120 + i * 2.2, H * 1.5 + 30 * math.sin(i / 25), 1.0])
            sx, sy = M @ wp
            G.append((sx, sy))
            if flat:
                cv2.circle(f, (int(sx), int(sy)), 20, (255, 0, 255), -1)
            else:
                R = cv2.getRotationMatrix2D((sp.shape[1] / 2, sp.shape[0] / 2), 25 * math.sin(i / 30), 1 + 0.12 * math.sin(i / 40))
                R[0, 2] += sx - sp.shape[1] / 2; R[1, 2] += sy - sp.shape[0] / 2
                wsp = cv2.warpAffine(sp, R, (W, H)); wm = cv2.warpAffine(spm, R, (W, H))
                f[wm > 127] = wsp[wm > 127]
        vw.write(f)
    vw.release()
    GT[path] = np.array(G)
    return P

def jitter(path):
    s = Stabilizer(path); s.analyze()
    hf = s.motion[:, :2] - gaussian_smooth(s.motion[:, :2], 8)
    return float(np.sqrt((hf[10:-10] ** 2).sum(1).mean()))

def centroids(path):
    cap = cv2.VideoCapture(path); out = []
    while True:
        ok, f = cap.read()
        if not ok: break
        m = (f[:, :, 2] > 200) & (f[:, :, 1] < 80) & (f[:, :, 0] > 200)
        ys, xs = np.nonzero(m)
        out.append((xs.mean(), ys.mean()) if len(xs) > 50 else (np.nan, np.nan))
    return np.array(out)

def hf_rms(c):
    c = c[~np.isnan(c).any(1)]
    return float(np.sqrt(((c - gaussian_smooth(c, 8)) ** 2).sum(1).mean()))

def test_stabilize(d):
    src, out = os.path.join(d, "a.mp4"), os.path.join(d, "a_s.mp4")
    make_shaky(src)
    s = Stabilizer(src); s.analyze(); p = s.plan(50, "crop"); s.export(out)
    a, b = jitter(src), jitter(out)
    print(f"[stabilize] jitter {a:.2f}px -> {b:.2f}px ({(1-b/a)*100:.0f}% less), max zoom {p.zoom.max():.3f}")
    assert b < a * .35

def ellipse_mask(cx, cy, rx, ry):
    m = np.zeros((H, W), np.uint8); cv2.ellipse(m, (int(cx), int(cy)), (int(rx), int(ry)), 0, 0, 360, 255, -1); return m

def test_subject(d):
    for flat in (False, True):
        kind = "flat" if flat else "textured"
        src = os.path.join(d, f"s_{kind}.mp4"); make_shaky(src, subject=True, flat=flat)
        raw = GT[src]
        s = Stabilizer(src); s.analyze(); i0 = 30; cx, cy = raw[i0]
        s.track_subject(i0, ellipse_mask(cx, cy, 31, 29))           # deliberately a bit loose (includes background)
        tc = s.subj["centers"]
        err = np.linalg.norm(tc - raw, axis=1)
        print(f"[track:{kind}] error vs exact ground truth: median {np.median(err):.2f}px  p95 {np.percentile(err, 95):.2f}px  max {err.max():.1f}px"
              f" | track-path jitter {hf_rms(tc):.2f}px vs true {hf_rms(raw):.2f}px")
        assert np.median(err) < (1.5 if not flat else 6), "tracker not accurate enough"
        if flat: continue
        for mode in ("follow", "center"):
            p = s.plan(50, "keep", subject=mode)
            c = np.array([s._M(p, i, W, H, 1.0) @ np.array([*raw[i], 1.0]) for i in range(len(raw))])   # where the subject lands in the output
            msg = f"[subject:{mode}] subject jitter in output {hf_rms(raw):.2f}px -> {hf_rms(c):.2f}px"
            if mode == "center":
                dist = np.linalg.norm(c - np.array([W / 2, H / 2]), axis=1)
                msg += f", distance from centre: median {np.median(dist):.1f}px, p95 {np.percentile(dist, 95):.1f}px"
                assert np.median(dist) < 4
            print(msg); assert hf_rms(c) < hf_rms(raw) * .35

def test_rolling():
    img = np.zeros((H, W, 3), np.uint8)
    for x in range(40, W, 40): cv2.line(img, (x, 0), (x, H), (255, 255, 255), 3)
    v, k = 12.0, 0.6
    ys = (np.arange(H) / H - .5) * k * v
    skew = np.stack([np.roll(img[r], int(round(ys[r])), axis=0) for r in range(H)])   # content shifted +d(y)
    def wob(im):
        cols = [np.argmax(im[r, :, 0].astype(int)) for r in range(0, H, 6)]
        return float(np.std(cols))
    fixed = rs_correct(skew, v, 0.0, k)
    print(f"[rolling] wobble {wob(skew):.2f}px -> {wob(fixed):.2f}px")
    assert wob(fixed) < wob(skew) * .4

def test_fill(d):
    world = World(); src = os.path.join(d, "f.mp4"); P = make_shaky(src, world=world)
    s = Stabilizer(src); s.analyze()
    res = {}
    for mode in ("keep", "fill"):
        p = s.plan(50, mode); fs = FrameSource(src); errs = []
        sigma = max(.5, (0.08 + .5 ** 1.5 * 2.2) * s.fps); S = gaussian_smooth(P, sigma)
        for i in range(20, 130, 5):
            o = s.render(i, fs); gt, _ = world.view(*S[i])
            M = s._M(p, i, W, H, 1.0)
            mk = cv2.warpAffine(np.full((H, W), 255, np.uint8), M, (W, H), borderMode=cv2.BORDER_CONSTANT)
            hole = cv2.dilate((mk < 255).astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
            if hole.sum() > 200: errs.append(np.abs(o[hole].astype(float) - gt[hole].astype(float)).mean())
        res[mode] = float(np.mean(errs))
    print(f"[fill] edge-pixel error vs ground truth: mirror {res['keep']:.1f} -> smart fill {res['fill']:.1f}")
    assert res["fill"] < res["keep"] * .8

if __name__ == "__main__":
    d = tempfile.mkdtemp()
    test_stabilize(d); test_subject(d); test_rolling(); test_fill(d)
    print("ALL PASS")
