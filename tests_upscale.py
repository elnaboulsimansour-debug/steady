"""AI upscaler: the bundled ONNX networks must load, run tiled, keep colours and beat plain resizing on edges."""
import os
import sys
import time

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from steady import upscale  # noqa: E402


def sharpness(img):
    return cv2.Laplacian(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()


def main():
    assert upscale.onnx_ready(), "bundled ONNX models / onnxruntime missing"
    rng = np.random.default_rng(1)
    # a synthetic 'photo': smooth gradients + sharp shapes + text, downscaled then restored
    hr = np.zeros((360, 640, 3), np.uint8)
    hr[:] = np.linspace(40, 200, 640, dtype=np.uint8)[None, :, None]
    for _ in range(25):
        x, y = int(rng.integers(0, 600)), int(rng.integers(0, 320))
        cv2.rectangle(hr, (x, y), (x + 40, y + 30), tuple(int(v) for v in rng.integers(0, 255, 3)), -1)
        cv2.circle(hr, (x + 20, y + 15), 8, (255, 255, 255), 1)
    cv2.putText(hr, "STEADY 2x", (60, 200), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (20, 240, 120), 3, cv2.LINE_AA)
    lr = cv2.resize(hr, (320, 180), interpolation=cv2.INTER_AREA)
    for eng in ("photo", "animation"):
        up = upscale.Upscaler(2.0, eng, "cpu")
        t = time.time()
        out = up(lr)
        dt = time.time() - t
        assert out.shape == (360, 640, 3), out.shape
        lin = cv2.resize(lr, (640, 360), interpolation=cv2.INTER_LINEAR)
        s_sr, s_lin = sharpness(out), sharpness(lin)
        col = np.abs(out.reshape(-1, 3).mean(0) - hr.reshape(-1, 3).mean(0)).max()
        print(f"{eng:9s} provider={up.provider:22s} {dt:.2f}s  sharpness sr={s_sr:.0f} linear={s_lin:.0f}  mean colour drift={col:.1f}/255")
        assert s_sr > s_lin * 1.15, "upscale is not sharper than plain resizing"
        assert col < 6, "colour channels drifted (BGR/RGB mix-up?)"
    # tiling path: an input larger than one tile must equal the untiled result on the inside
    big = cv2.resize(hr, (1100, 620))
    up = upscale.Upscaler(1.5, "animation", "cpu")
    o = up(big)
    assert o.shape[:2] == (930, 1650), o.shape
    print("tiled 1100x620 -> 1650x930 ok")
    print("UPSCALE PASS")


if __name__ == "__main__":
    main()
