"""Clone Vibe test: palette moves toward the reference, light is re-shaped, skin stays natural."""
import os, sys, tempfile
import cv2, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from steady.look import Look, _lab, hue_deg, skin_mask
from tools.make_demo import make_demo

def reference(w=800, h=500):
    y, x = np.mgrid[0:h, 0:w].astype(np.float32); t = (1 - y / h)[..., None]
    teal, orange = np.array([135, 120, 25], np.float32), np.array([60, 150, 250], np.float32)     # BGR
    img = teal * (1 - t) + orange * t
    img *= (0.55 + 0.45 * (1 - ((x - w * 0.25) ** 2 + (y - h * 0.3) ** 2) ** 0.5 / (0.9 * w)))[..., None]   # light from the left, dark corners
    return np.clip(img, 0, 255).astype(np.uint8)

def main():
    d = tempfile.mkdtemp(); p = os.path.join(d, "d.mp4"); make_demo(p, seconds=1.0, car=False)
    f = cv2.VideoCapture(p).read()[1]
    cv2.ellipse(f, (480, 400), (46, 58), 0, 0, 360, (140, 172, 224), -1)                 # skin-tone "face" (RGB 224,172,140)
    skin = np.zeros(f.shape[:2], bool); cv2.ellipse(skin.view(np.uint8), (480, 400), (30, 40), 0, 0, 360, 1, -1); skin = skin.view(bool) if False else (cv2.ellipse(np.zeros(f.shape[:2], np.uint8), (480, 400), (30, 40), 0, 0, 360, 1, -1) > 0)
    bg = ~(cv2.dilate(skin.astype(np.uint8), np.ones((90, 90), np.uint8)) > 0)
    ref = reference(); la, lb = _lab(ref)[..., 1].mean(), _lab(ref)[..., 2].mean()
    ab_ref = np.array([la, lb])
    ab = lambda im: np.array([_lab(im)[..., 1][bg].mean(), _lab(im)[..., 2][bg].mean()])
    out = Look(ref, strength=0.9, skin=0.9).apply(f); out_np = Look(ref, strength=0.9, skin=0.0).apply(f)
    L0 = Look(ref, strength=0.9, skin=0.9)
    def pal_dist(im):                          # mean distance of every colour to its NEAREST reference-palette colour
        a = _lab(im)[..., 1:][bg][::7].astype(np.float64)
        return float(np.sqrt(((a[:, None, :] - L0.pal_r[None].astype(np.float64)) ** 2).sum(-1)).min(1).mean())
    d0, d1 = pal_dist(f), pal_dist(out)
    print(f"[vibe] distance of footage colours to the reference palette {d0:.1f} -> {d1:.1f} ({(1 - d1 / d0) * 100:.0f}% closer)")
    h0, h1, h2 = hue_deg(f, skin), hue_deg(out, skin), hue_deg(out_np, skin)
    print(f"[vibe] skin hue shift: protected {abs(h1 - h0):.1f} deg  vs unprotected {abs(h2 - h0):.1f} deg")
    Lc = lambda im: _lab(im)[..., 0][bg].std()
    print(f"[vibe] lightness spread (contrast) {Lc(f):.1f} -> {Lc(out):.1f}; skin mask covers the face: {skin_mask(f)[skin].mean():.2f}, background {skin_mask(f)[bg].mean():.3f}")
    assert d1 < d0 * 0.6 and abs(h1 - h0) < 6 and abs(h2 - h0) > abs(h1 - h0) * 1.5 and skin_mask(f)[skin].mean() > 0.6
    cv2.imwrite("/home/claude/vibe_cmp.png", np.hstack([cv2.resize(f, (640, 360)), cv2.resize(ref, (640, 360)), cv2.resize(out, (640, 360))]))
    print("VIBE PASS")

if __name__ == "__main__":
    main()
