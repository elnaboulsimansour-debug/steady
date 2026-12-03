"""Procedural demo footage (street at dusk + a red car) with realistic handheld shake. Used by the tutorial."""
import math, sys
import cv2
import numpy as np

W, H = 960, 540


def build_world(seed=3):
    rng = np.random.default_rng(seed)
    Wd, Hd = W * 3, H * 3
    img = np.zeros((Hd, Wd, 3), np.uint8)
    top, bot = np.array([60, 30, 20]), np.array([120, 175, 255])       # BGR: deep blue -> warm horizon
    hor = int(Hd * 0.60)
    for y in range(hor):
        t = (y / hor) ** 1.4
        img[y, :] = (top * (1 - t) + bot * t).astype(np.uint8)
    cv2.circle(img, (int(Wd * 0.62), int(hor - 120)), 70, (190, 230, 255), -1)
    img = cv2.GaussianBlur(img, (0, 0), 2)
    for k, (col, amp, base) in enumerate([((95, 70, 60), 140, hor - 40), ((70, 52, 45), 100, hor - 5)]):
        xs = np.arange(0, Wd, 20)
        ys = base - amp * (0.5 + 0.5 * np.sin(xs / (260 + 90 * k) + k * 2)) - rng.integers(0, 40, len(xs))
        pts = np.array([[0, hor + 40]] + list(zip(xs, ys.astype(int))) + [[Wd, hor + 40]], np.int32)
        cv2.fillPoly(img, [pts], col)
    x = 0
    while x < Wd:                                                          # buildings with lit windows
        bw, bh = int(rng.integers(90, 210)), int(rng.integers(160, 560))
        c = int(rng.integers(30, 70))
        cv2.rectangle(img, (x, hor - bh), (x + bw, hor + 30), (c + 8, c, c - 8 if c > 8 else 0), -1)
        for wy in range(hor - bh + 18, hor - 10, 34):
            for wx in range(x + 12, x + bw - 18, 28):
                lit = rng.random() < 0.55
                cv2.rectangle(img, (wx, wy), (wx + 14, wy + 20), (110, 205, 250) if lit else (c + 25, c + 18, c + 10), -1)
        x += bw + int(rng.integers(0, 14))
    cv2.rectangle(img, (0, hor + 30), (Wd, Hd), (52, 50, 50), -1)                           # road
    cv2.rectangle(img, (0, hor + 30), (Wd, hor + 52), (110, 110, 105), -1)                   # curb
    ry = hor + 260
    for x in range(0, Wd, 130):
        cv2.rectangle(img, (x, ry), (x + 70, ry + 9), (225, 225, 220), -1)
    for _ in range(60):                                                                      # trees / lamps
        x = int(rng.integers(0, Wd)); cv2.line(img, (x, hor + 30), (x, hor - 90), (40, 55, 40), 5)
        cv2.circle(img, (x, hor - 100), int(rng.integers(22, 40)), (35, int(rng.integers(80, 130)), 40), -1)
    noise = rng.normal(0, 4, img.shape).astype(np.int16)
    return np.clip(img.astype(np.int16) + noise, 0, 255).astype(np.uint8), hor


def car_sprite():
    w, h = 190, 84
    s = np.zeros((h, w, 3), np.uint8); a = np.zeros((h, w), np.uint8)
    cv2.rectangle(s, (4, 30), (w - 4, 66), (35, 35, 215), -1); cv2.rectangle(a, (4, 30), (w - 4, 66), 255, -1)
    pts = np.array([[36, 30], [58, 8], [124, 8], [150, 30]], np.int32); cv2.fillPoly(s, [pts], (30, 30, 190)); cv2.fillPoly(a, [pts], 255)
    for x0, x1 in ((62, 90), (96, 122)):
        cv2.rectangle(s, (x0, 13), (x1, 29), (225, 205, 150), -1)
    cv2.rectangle(s, (4, 52), (w - 4, 56), (20, 20, 120), -1)
    cv2.rectangle(s, (w - 14, 38), (w - 4, 46), (120, 240, 255), -1); cv2.rectangle(s, (4, 38), (14, 46), (40, 40, 255), -1)
    for cx in (44, 148):
        cv2.circle(s, (cx, 68), 15, (25, 25, 25), -1); cv2.circle(a, (cx, 68), 15, 255, -1); cv2.circle(s, (cx, 68), 7, (170, 170, 170), -1)
        cv2.line(s, (cx - 6, 68), (cx + 6, 68), (60, 60, 60), 2)
    cv2.putText(s, "STEADY", (70, 52), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
    return s, a


def make_demo(path, seconds=9.0, fps=30, shake=1.0, seed=5, car=True):
    world, hor = build_world()
    sp, spa = car_sprite()
    rng = np.random.default_rng(seed)
    n = int(seconds * fps)
    vw = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), fps, (W, H))
    jx = jy = ja = 0.0
    sx0 = W * 1.5 - 330
    for i in range(n):
        jx = 0.82 * jx + rng.normal(0, 2.4 * shake); jy = 0.82 * jy + rng.normal(0, 2.4 * shake); ja = 0.85 * ja + rng.normal(0, 0.0035 * shake)
        cx = W * 1.5 + 1.1 * i + 18 * math.sin(i / 45) + jx
        cy = hor - 30 + 8 * math.sin(i / 60) + jy
        M = cv2.getRotationMatrix2D((cx, cy), math.degrees(ja), 1.0)
        M[0, 2] += W / 2 - cx; M[1, 2] += H / 2 - cy
        f = cv2.warpAffine(world, M, (W, H), flags=cv2.INTER_LINEAR)
        if car:
            wp = np.array([sx0 + 4.4 * i, hor + 125, 1.0]); px, py = M @ wp
            R = np.float32([[1, 0, px - sp.shape[1] / 2], [0, 1, py - sp.shape[0] / 2]])
            ws = cv2.warpAffine(sp, R, (W, H)); wa = cv2.warpAffine(spa, R, (W, H))
            f[wa > 127] = ws[wa > 127]
        vw.write(f)
    vw.release()


if __name__ == "__main__":
    make_demo(sys.argv[1] if len(sys.argv) > 1 else "demo_shaky.mp4")
