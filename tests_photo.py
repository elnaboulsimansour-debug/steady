"""Photo develop engine: white balance, curve, colour mixer, detail, geometry, presets, histogram."""
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from steady.photo import (BAND_NAMES, ColourMix, Curve, Detail, Geometry, PhotoEdit, WhiteBalance,  # noqa: E402
                          PRESET_NAMES, apply_curve, apply_detail, apply_geom, apply_mix, apply_preset,
                          apply_wb, auto_tone, develop, histogram, neutral_from_patch)


def frame():
    """A test photo: grey ramp, a known-grey patch, saturated colour blocks and fine texture."""
    rng = np.random.default_rng(11)
    f = np.zeros((300, 480, 3), np.uint8)
    f[:] = np.linspace(18, 238, 480, dtype=np.uint8)[None, :, None]
    f[20:70, 20:90] = (128, 128, 128)                      # neutral grey patch
    cols = [(40, 40, 220), (40, 140, 240), (40, 220, 230), (60, 200, 60), (220, 200, 40), (220, 60, 160)]
    for i, c in enumerate(cols):
        f[110:170, 20 + i * 72: 80 + i * 72] = c
    f[200:260, 60:200] = rng.integers(0, 255, (60, 140, 3), dtype=np.uint8)   # texture
    return f


def main():
    f = frame()

    # ---------------- white balance
    warm = apply_wb(f, WhiteBalance(temp_k=60))
    cool = apply_wb(f, WhiteBalance(temp_k=-60))
    assert warm[:, :, 2].mean() > f[:, :, 2].mean() and warm[:, :, 0].mean() < f[:, :, 0].mean()
    assert cool[:, :, 0].mean() > f[:, :, 0].mean() and cool[:, :, 2].mean() < f[:, :, 2].mean()
    print(f"white balance ok   R {f[:,:,2].mean():.0f} -> warm {warm[:,:,2].mean():.0f} / cool {cool[:,:,2].mean():.0f}")

    # eyedropper: a cast image, neutralised on its grey patch, must come back grey
    cast = np.clip(f.astype(np.float32) * np.float32([0.80, 1.0, 1.22]), 0, 255).astype(np.uint8)
    t, ti = neutral_from_patch(cast, 55, 45)
    fixed = apply_wb(cast, WhiteBalance(temp_k=t, tint=ti))
    patch = fixed[20:70, 20:90].reshape(-1, 3).mean(0)
    spread = float(patch.max() - patch.min())
    before = float(np.ptp(cast[20:70, 20:90].reshape(-1, 3).mean(0)))
    assert spread < before * 0.45, f"eyedropper did not neutralise ({before:.1f} -> {spread:.1f})"
    print(f"eyedropper   ok   channel spread on the grey patch {before:.1f} -> {spread:.1f}")

    # ---------------- tone curve
    lift = apply_curve(f, Curve(shadows=60))
    dark = f.mean(2) < 60
    assert lift.mean(2)[dark].mean() > f.mean(2)[dark].mean() + 4, "curve shadows did nothing"
    hi = apply_curve(f, Curve(highlights=-60))
    bright = f.mean(2) > 200
    assert hi.mean(2)[bright].mean() < f.mean(2)[bright].mean() - 4, "curve highlights did nothing"
    assert abs(float(lift.mean(2)[bright].mean()) - float(f.mean(2)[bright].mean())) < 9, "shadow region leaked into highlights"
    print("tone curve   ok   regions move independently")

    lut = Curve(points=[(0.0, 0.0), (0.5, 0.75), (1.0, 1.0)]).lut()
    assert lut[128] > 150 and lut[0] < 12 and lut[255] > 243, f"spline wrong: {lut[0]}, {lut[128]}, {lut[255]}"
    assert np.all(np.diff(lut.astype(int)) >= -1), "spline is not monotone"
    print(f"curve spline ok   midpoint 128 -> {lut[128]}, monotone")

    # ---------------- colour mixer
    m = apply_mix(f, ColourMix(sat={"red": 90}))
    hsv0, hsv1 = cv2.cvtColor(f, cv2.COLOR_BGR2HSV), cv2.cvtColor(m, cv2.COLOR_BGR2HSV)
    red = (hsv0[:, :, 0] < 10) & (hsv0[:, :, 1] > 90)
    grn = (np.abs(hsv0[:, :, 0].astype(int) - 55) < 12) & (hsv0[:, :, 1] > 90)
    assert hsv1[:, :, 1][red].mean() > hsv0[:, :, 1][red].mean() + 5, "red saturation did nothing"
    assert abs(float(hsv1[:, :, 1][grn].mean()) - float(hsv0[:, :, 1][grn].mean())) < 4, "red band leaked into green"
    print(f"colour mixer ok   red sat {hsv0[:,:,1][red].mean():.0f} -> {hsv1[:,:,1][red].mean():.0f}, green untouched")
    lum = apply_mix(f, ColourMix(lum={"blue": -70}))
    blu = (np.abs(hsv0[:, :, 0].astype(int) - 110) < 14) & (hsv0[:, :, 1] > 90)
    if blu.sum() > 50:
        assert cv2.cvtColor(lum, cv2.COLOR_BGR2HSV)[:, :, 2][blu].mean() < hsv0[:, :, 2][blu].mean() - 10
        print("band luminance ok")

    # ---------------- detail
    sh = apply_detail(f, Detail(sharpen=80, radius=1.2))
    v0 = cv2.Laplacian(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()
    v1 = cv2.Laplacian(cv2.cvtColor(sh, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()
    assert v1 > v0 * 1.25, f"sharpen did nothing ({v0:.0f} -> {v1:.0f})"
    noisy = np.clip(f.astype(np.int16) + np.random.default_rng(2).normal(0, 14, f.shape), 0, 255).astype(np.uint8)
    dn = apply_detail(noisy, Detail(denoise_luma=70, denoise_colour=60))
    flat0 = noisy[25:65, 25:85].std()      # the neutral patch: genuinely flat, so std here IS the noise
    flat1 = dn[25:65, 25:85].std()
    assert flat1 < flat0 * 0.7, f"denoise did nothing ({flat0:.1f} -> {flat1:.1f})"
    print(f"detail       ok   sharpen {v0:.0f} -> {v1:.0f}, noise in a flat area {flat0:.1f} -> {flat1:.1f}")

    # ---------------- geometry
    c = apply_geom(f, Geometry(crop=(0.25, 0.25, 0.75, 0.75)))
    assert c.shape[:2] == (150, 240), c.shape
    r = apply_geom(f, Geometry(rotate90=1))
    assert r.shape[:2] == (480, 300), r.shape
    st = apply_geom(f, Geometry(angle=5))
    assert st.shape == f.shape, "straighten changed the frame size"
    corner = st[:6, :6].mean()
    assert corner > 5, "straighten left empty corners"
    fl = apply_geom(f, Geometry(flip_h=True))
    assert np.array_equal(fl[:, ::-1], f), "flip is not its own inverse"
    print("geometry     ok   crop, rotate, straighten (no empty corners), flip")

    # ---------------- histogram
    h = histogram(f)
    assert set("bgry") <= set(h) and len(h["y"]) == 128
    assert 0.0 <= h["clipped_white"] <= 1.0
    blown = np.full_like(f, 255)
    assert histogram(blown)["clipped_white"] > 0.9, "clipping warning does not fire"
    print(f"histogram    ok   128 bins per channel, clipping flags work")

    # ---------------- auto + presets
    flat = np.clip(f.astype(np.float32) * 0.42 + 80, 0, 255).astype(np.uint8)
    wb, g = auto_tone(flat)
    out = develop(flat, PhotoEdit(wb=wb, grade=g))
    y0, y1 = cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY), cv2.cvtColor(out, cv2.COLOR_BGR2GRAY)
    s0 = float(np.percentile(y0, 99) - np.percentile(y0, 1))
    s1 = float(np.percentile(y1, 99) - np.percentile(y1, 1))
    assert s1 > s0 * 1.25, f"auto tone did not open the image up ({s0:.0f} -> {s1:.0f})"
    print(f"auto tone    ok   tonal range {s0:.0f} -> {s1:.0f}")

    for name in PRESET_NAMES:
        ed = apply_preset(name, f)
        o = develop(f, ed)
        assert o.dtype == np.uint8 and o.shape[2] == 3
    print(f"presets      ok   {len(PRESET_NAMES)} develop without error")

    # ---------------- non-destructive + round-trip
    ed = PhotoEdit(wb=WhiteBalance(temp_k=20), grade=apply_preset("Punchy").grade,
                   curve=Curve(shadows=12, points=[(0.0, 0.05), (1.0, 1.0)]),
                   mix=ColourMix(sat={"blue": 20}), detail=Detail(sharpen=30),
                   geom=Geometry(crop=(0.1, 0.1, 0.9, 0.9), angle=2))
    src = f.copy()
    develop(f, ed)
    assert np.array_equal(f, src), "develop modified the original pixels"
    back = PhotoEdit.from_dict(ed.dict())
    assert back.dict() == ed.dict(), "PhotoEdit does not round-trip through a dict"
    print("non-destructive ok  original untouched, state round-trips")

    neutral = develop(f, PhotoEdit())
    assert np.array_equal(neutral, f), "a neutral edit changed the photo"
    print("neutral      ok   bit-identical")
    print("PHOTO PASS")


if __name__ == "__main__":
    main()
