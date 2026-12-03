"""Colour grading + masking: every control must move the image the way its name promises."""
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from steady.grade import Grade, Mask, PRESETS, apply_grade, mask_alpha, process  # noqa: E402


def frame():
    rng = np.random.default_rng(4)
    f = np.zeros((240, 400, 3), np.uint8)
    f[:] = np.linspace(20, 230, 400, dtype=np.uint8)[None, :, None]       # dark -> bright ramp
    f[:80] = (60, 90, 160)                                                # warm-ish band
    f[160:] = (150, 110, 60)                                              # cool-ish band
    for _ in range(14):
        x, y = int(rng.integers(0, 360)), int(rng.integers(0, 200))
        cv2.rectangle(f, (x, y), (x + 30, y + 24), tuple(int(v) for v in rng.integers(0, 255, 3)), -1)
    f[100:140, 180:220] = (rng.integers(0, 255, (40, 40, 3))).astype(np.uint8)   # fine detail under the mask
    return f


def luma(a):
    return float(cv2.cvtColor(a, cv2.COLOR_BGR2GRAY).mean())


def sat(a):
    return float(cv2.cvtColor(a, cv2.COLOR_BGR2HSV)[:, :, 1].mean())


def main():
    f = frame()
    base_l, base_s = luma(f), sat(f)

    out = apply_grade(f, Grade(exposure=40))
    assert luma(out) > base_l + 15, "exposure did not brighten"
    out = apply_grade(f, Grade(exposure=-40))
    assert luma(out) < base_l - 15, "negative exposure did not darken"
    print(f"exposure  ok   {base_l:.0f} -> +{luma(apply_grade(f, Grade(exposure=40))):.0f} / -{luma(apply_grade(f, Grade(exposure=-40))):.0f}")

    hi = apply_grade(f, Grade(contrast=50))
    lo = apply_grade(f, Grade(contrast=-50))
    assert hi.std() > f.std() * 1.1 and lo.std() < f.std() * 0.95, "contrast wrong direction"
    print(f"contrast  ok   std {f.std():.1f} -> {hi.std():.1f} / {lo.std():.1f}")

    assert sat(apply_grade(f, Grade(saturation=60))) > base_s + 8
    bw = apply_grade(f, Grade(saturation=-100))
    assert sat(bw) < 6, f"B&W still saturated ({sat(bw):.1f})"
    print(f"saturation ok  {base_s:.0f} -> {sat(apply_grade(f, Grade(saturation=60))):.0f} / bw {sat(bw):.1f}")

    warm, cool = apply_grade(f, Grade(temp=60)), apply_grade(f, Grade(temp=-60))
    assert warm[:, :, 2].mean() > f[:, :, 2].mean() and warm[:, :, 0].mean() < f[:, :, 0].mean()
    assert cool[:, :, 0].mean() > f[:, :, 0].mean() and cool[:, :, 2].mean() < f[:, :, 2].mean()
    print(f"temperature ok R {f[:,:,2].mean():.0f} -> warm {warm[:,:,2].mean():.0f} / cool {cool[:,:,2].mean():.0f}")

    g = Grade(highlights=-60)
    o = apply_grade(f, g)
    br = f[:, :, :].mean(2) > 170
    dk = f[:, :, :].mean(2) < 70
    assert o.mean(2)[br].mean() < f.mean(2)[br].mean() - 10, "highlights unchanged"
    assert abs(o.mean(2)[dk].mean() - f.mean(2)[dk].mean()) < 8, "highlight control moved the shadows"
    print("highlights ok  (bright pixels down, dark pixels held)")

    o = apply_grade(f, Grade(shadows=60))
    assert o.mean(2)[dk].mean() > f.mean(2)[dk].mean() + 8, "shadows unchanged"
    print("shadows   ok")

    sh = apply_grade(f, Grade(sharpen=70))
    sv = cv2.Laplacian(cv2.cvtColor(sh, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()
    bv = cv2.Laplacian(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()
    assert sv > bv * 1.2, "sharpen did nothing"
    print(f"sharpen   ok   {bv:.0f} -> {sv:.0f}")

    v = apply_grade(f, Grade(vignette=80))
    h, w = f.shape[:2]
    cen = v[h // 2 - 20:h // 2 + 20, w // 2 - 20:w // 2 + 20].mean()
    cor = np.mean([v[:30, :30].mean(), v[-30:, -30:].mean()])
    cen0 = f[h // 2 - 20:h // 2 + 20, w // 2 - 20:w // 2 + 20].mean()
    cor0 = np.mean([f[:30, :30].mean(), f[-30:, -30:].mean()])
    assert (cen / max(cor, 1)) > (cen0 / max(cor0, 1)) * 1.15, "vignette did not darken corners"
    print("vignette  ok   (corners darker than centre)")

    assert apply_grade(f, Grade()).tobytes() == f.tobytes(), "neutral grade changed pixels"
    print("neutral   ok   (bit-identical)")

    for name in PRESETS:
        o = apply_grade(f, Grade.from_preset(name))
        assert o.shape == f.shape and o.dtype == np.uint8
    print(f"presets   ok   {len(PRESETS)} looks render")

    # ---------------- masks
    mk = Mask(on=True, shape="ellipse", cx=0.5, cy=0.5, rx=0.25, ry=0.25, feather=30)
    a = mask_alpha(mk, 400, 240)
    assert a[120, 200] > 0.95 and a[5, 5] < 0.05, "ellipse alpha wrong"
    inv = mask_alpha(Mask(on=True, invert=True, rx=0.25, ry=0.25, feather=30), 400, 240)
    assert abs((a + inv) - 1).max() < 1e-5, "invert is not the complement"
    print("mask alpha ok  (inside 1, outside 0, invert exact)")

    out = process(f, Grade(saturation=-100), mk)
    inside = cv2.cvtColor(out[110:130, 190:210], cv2.COLOR_BGR2HSV)[:, :, 1].mean()
    outside = cv2.cvtColor(out[:20, :20], cv2.COLOR_BGR2HSV)[:, :, 1].mean()
    out_src = cv2.cvtColor(f[:20, :20], cv2.COLOR_BGR2HSV)[:, :, 1].mean()
    assert inside < 6 and abs(outside - out_src) < 2, f"mask leaked (in {inside:.1f}, out {outside:.1f} vs {out_src:.1f})"
    print(f"mask grade ok  inside sat {inside:.1f}, outside untouched")

    blur = process(f, None, Mask(on=True, fx="blur", amount=90, rx=0.25, ry=0.25, feather=10))
    vin = cv2.Laplacian(cv2.cvtColor(blur[105:135, 185:215], cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()
    vsrc = cv2.Laplacian(cv2.cvtColor(f[105:135, 185:215], cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()
    assert vin < vsrc * 0.5, "mask blur did nothing"
    print(f"mask blur  ok  detail {vsrc:.0f} -> {vin:.0f}")

    dark = process(f, None, Mask(on=True, fx="darken", amount=80, rx=0.25, ry=0.25, feather=10))
    assert dark[115:125, 195:205].mean() < f[115:125, 195:205].mean() * 0.5
    print("mask darken ok")

    poly = Mask(on=True, shape="poly", poly=[(0.1, 0.1), (0.4, 0.12), (0.35, 0.5), (0.08, 0.42)], feather=12)
    pa = mask_alpha(poly, 400, 240)
    assert pa[60, 80] > 0.9 and pa[220, 380] < 0.05, "polygon mask wrong"
    print("mask poly  ok")

    # ---------------- the export must carry the grade AND the mask, not just the preview
    import os
    import tempfile
    src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "footage", "bbb1080.mp4")
    if os.path.isfile(src):
        from steady.core import Stabilizer
        cap = cv2.VideoCapture(src)
        cap.set(cv2.CAP_PROP_POS_FRAMES, 500)
        _ok, ref = cap.read()
        cap.release()
        src_sat = sat(ref)
        out = os.path.join(tempfile.mkdtemp(), "graded.mp4")
        st = Stabilizer(src)
        st.analyze()
        pl = st.plan(50, "crop")
        pl.grade = Grade.from_preset("bw")
        pl.mask = Mask(on=True, fx="darken", amount=90, rx=0.2, ry=0.2, feather=20)
        st.export(out, quality=20, plan=pl)
        cap = cv2.VideoCapture(out)
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(n * 0.7))
        _ok, fr = cap.read()
        cap.release()
        h, w = fr.shape[:2]
        e_sat = sat(fr)
        centre = fr[int(h * .46):int(h * .54), int(w * .46):int(w * .54)].mean()
        corner = fr[:int(h * .12), :int(w * .12)].mean()
        # a greyscale frame still shows a little chroma after H.264 in yuv420p, so compare against the source
        assert e_sat < src_sat * 0.3, f"grade missing from the export (sat {e_sat:.1f} vs source {src_sat:.1f})"
        assert centre < corner * 0.6, f"mask missing from the export (centre {centre:.0f}, corner {corner:.0f})"
        print(f"export    ok   saturation {src_sat:.0f} -> {e_sat:.1f}, mask centre {centre:.0f} vs corner {corner:.0f}")
    else:
        print("export    skipped (no footage)")
    print("GRADE PASS")


if __name__ == "__main__":
    main()
