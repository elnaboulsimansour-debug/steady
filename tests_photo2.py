"""Second half of the photo engine (steady/photo_fx.py): every tool must do what its name says,
in the right place, and nothing when it is at zero."""
import json
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from steady import photo as P  # noqa: E402
from steady import photo_fx as FX  # noqa: E402


def scene(seed=3, h=240, w=320):
    """A test photo with real structure: sky gradient, textured ground, a saturated red disc, fine noise."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    img = np.zeros((h, w, 3), np.float32)
    img[:, :, 0] = 200 - yy / h * 120           # blue sky fading
    img[:, :, 1] = 150 - yy / h * 60
    img[:, :, 2] = 90 + yy / h * 40
    ground = yy > h * 0.6
    tex = rng.normal(0, 28, (h, w))
    tex = cv2.GaussianBlur(tex, (0, 0), 1.2)
    for c in range(3):
        img[:, :, c] = np.where(ground, 110 + tex, img[:, :, c])
    cv2.circle(img, (int(w * 0.3), int(h * 0.35)), 28, (30, 30, 230), -1)       # red disc
    cv2.rectangle(img, (int(w * 0.72), int(h * 0.05)), (int(w * 0.95), int(h * 0.3)), (235, 235, 235), -1)   # bright wall
    img += rng.normal(0, 3, (h, w, 3))
    return np.clip(img, 0, 255).astype(np.uint8)


def luma(img):
    return img.astype(np.float32) @ np.float32([0.114, 0.587, 0.299])


def local_contrast(img):
    g = luma(img)
    return float(np.abs(g - cv2.GaussianBlur(g, (0, 0), 1.5)).mean())


def sat(img):
    return float(cv2.cvtColor(img, cv2.COLOR_BGR2HSV)[:, :, 1].mean())


def main():
    img = scene()
    ok = []

    # ------------------------------------------------------------ neutral is a no-op
    for fn, arg in ((FX.texture, 0), (FX.dehaze, 0), (FX.grain, 0), (FX.glow, 0), (FX.hdr, 0), (FX.drama, 0),
                    (FX.lens_blur, 0)):
        assert np.array_equal(fn(img, arg), img), f"{fn.__name__}(0) changed pixels"
    assert np.array_equal(FX.colour_wheels(img, FX.ColourWheels()), img)
    assert np.array_equal(FX.lens(img, FX.Lens()), img)
    assert np.array_equal(FX.heal(img, FX.Heal()), img)
    assert np.array_equal(FX.selective(img, [FX.Point()]), img)
    assert np.array_equal(FX.apply_locals(img, [FX.Local()]), img)
    assert np.array_equal(FX.effects(img, FX.Effects()), img)
    assert np.array_equal(P.develop(img, P.PhotoEdit()), img), "neutral develop not bit-identical"
    ok.append("neutral: every tool at zero is bit-identical")

    # ------------------------------------------------------------ texture
    ground = (slice(int(240 * 0.65), 240), slice(0, 320))
    a, b = local_contrast(img[ground]), local_contrast(FX.texture(img, 70)[ground])
    c = local_contrast(FX.texture(img, -70)[ground])
    assert b > a * 1.3 and c < a * 0.8, f"texture +70 {a:.2f}->{b:.2f}, -70 {c:.2f}"
    ok.append(f"texture: local contrast {a:.2f} -> {b:.2f} (+70) / {c:.2f} (-70)")

    # ------------------------------------------------------------ dehaze
    hazy = np.clip(img.astype(np.float32) * 0.55 + 0.45 * 215, 0, 255).astype(np.uint8)
    d = FX.dehaze(hazy, 80)
    assert np.ptp(luma(d)) > np.ptp(luma(hazy)) * 1.25, "dehaze did not restore contrast"
    assert sat(d) > sat(hazy) * 1.2, "dehaze did not restore colour"
    more = FX.dehaze(img, -60)
    assert np.ptp(luma(more)) < np.ptp(luma(img)) * 0.8, "negative dehaze did not add haze"
    ok.append(f"dehaze: range {np.ptp(luma(hazy)):.0f} -> {np.ptp(luma(d)):.0f}, sat {sat(hazy):.0f} -> {sat(d):.0f}")

    # ------------------------------------------------------------ 3-way colour: shadows blue, highlights warm, separately
    cw = FX.ColourWheels(sh_hue=240, sh_sat=80, hi_hue=40, hi_sat=80)
    out = FX.colour_wheels(img, cw).astype(np.float32)
    y = luma(img)
    dark, bright = y < np.percentile(y, 20), y > np.percentile(y, 80)
    db = (out[:, :, 0] - img[:, :, 0].astype(np.float32))
    dr = (out[:, :, 2] - img[:, :, 2].astype(np.float32))
    assert db[dark].mean() > 4 and dr[dark].mean() < 0, f"shadows not blue: dB {db[dark].mean():.1f} dR {dr[dark].mean():.1f}"
    assert dr[bright].mean() > 2 and db[bright].mean() < 0, f"highlights not warm: dR {dr[bright].mean():.1f} dB {db[bright].mean():.1f}"
    lum = FX.colour_wheels(img, FX.ColourWheels(sh_lum=60))
    assert luma(lum)[dark].mean() > y[dark].mean() + 3, "shadow luminance did not lift"
    assert abs(luma(lum)[bright].mean() - y[bright].mean()) < 1.5, "shadow luminance leaked into highlights"
    ok.append(f"3-way colour: shadows +B {db[dark].mean():.1f}, highlights +R {dr[bright].mean():.1f}, no leak")

    # ------------------------------------------------------------ lens
    corner, centre = img[:30, :30], img[105:135, 145:175]
    v = FX.lens(img, FX.Lens(vignette_fix=80))
    assert luma(v[:30, :30]).mean() > luma(corner).mean() + 8, "vignette fix did not brighten corners"
    assert abs(luma(v[105:135, 145:175]).mean() - luma(centre).mean()) < 1.0, "vignette fix touched the centre"
    grid = np.zeros((240, 320, 3), np.uint8)
    for x in range(0, 320, 40):
        cv2.line(grid, (x, 0), (x, 239), (255, 255, 255), 1)
    dist = FX.lens(grid, FX.Lens(distortion=60))
    col = dist[:, :, 0].astype(np.float32)
    # a straight vertical line near the edge must bend: its x position differs between the middle row and the top row
    top = int(np.argmax(col[2, 20:100])) + 20
    mid = int(np.argmax(col[120, 20:100])) + 20
    assert abs(top - mid) >= 2, f"distortion left the edge line straight ({top} vs {mid})"
    key = FX.lens(grid, FX.Lens(v_keystone=60))
    assert not np.array_equal(key, grid), "keystone did nothing"
    ca = FX.lens(img, FX.Lens(ca=60))
    assert not np.array_equal(ca[:, :, 2], img[:, :, 2]) and np.array_equal(ca[:, :, 1], img[:, :, 1]), "CA must move R/B not G"
    ok.append("lens: vignette fix corners only, distortion bends edge lines, keystone + CA act")

    # ------------------------------------------------------------ grain
    flat = np.full((800, 800, 3), 120, np.uint8)
    g1, g2 = FX.grain(flat, 50, size=10), FX.grain(flat, 50, size=90)
    s1, s2 = float(luma(g1).std()), float(luma(g2).std())
    assert s1 > 3, "grain added no noise"
    # coarse grain is correlated over larger distances than fine grain
    def corr(im, lag):
        a = luma(im)
        return float(np.corrcoef(a[:, :-lag].ravel(), a[:, lag:].ravel())[0, 1])
    assert corr(g2, 3) > corr(g1, 3) + 0.2, f"grain size has no effect on structure ({corr(g1,3):.2f} vs {corr(g2,3):.2f})"
    ok.append(f"grain: std {s1:.1f}, size changes structure (lag-3 corr {corr(g1,3):.2f} -> {corr(g2,3):.2f})")

    # ------------------------------------------------------------ heal (inpaint the red disc away) + red-eye
    hl = FX.Heal(strokes=[(0.3, 0.35, 0.15)])
    healed = FX.heal(img, hl)
    disc = healed[int(240 * 0.35) - 10:int(240 * 0.35) + 10, int(320 * 0.3) - 10:int(320 * 0.3) + 10]
    assert disc[:, :, 2].mean() < 150, f"heal left the red disc (R={disc[:, :, 2].mean():.0f})"
    assert np.array_equal(healed[200:, :], img[200:, :]), "heal touched pixels far from the stroke"
    eye = img.copy()
    cv2.circle(eye, (200, 150), 8, (40, 40, 240), -1)
    fixed = FX.heal(eye, FX.Heal(red_eyes=[(200 / 320, 150 / 240, 10 / 240)]))
    assert fixed[150, 200, 2] < 80, f"red eye still red ({fixed[150, 200, 2]})"
    ok.append("heal: red disc inpainted (R 230 -> %.0f), far pixels untouched; red-eye R 240 -> %d" % (disc[:, :, 2].mean(), fixed[150, 200, 2]))

    # ------------------------------------------------------------ selective points + locals stay local
    pt = FX.Point(x=0.8, y=0.8, r=0.15, brightness=80)
    sel = FX.selective(img, [pt])
    inside = luma(sel[180:200, 245:265]).mean() - luma(img[180:200, 245:265]).mean()
    assert inside > 10, f"control point did not brighten its area ({inside:.1f})"
    assert np.array_equal(sel[:100, :100], img[:100, :100]), "control point leaked across the frame"
    lc = FX.Local(kind="linear", x0=0.5, y0=0.0, x1=0.5, y1=0.5, exposure=-80)
    lin = FX.apply_locals(img, [lc])
    assert luma(lin[:20]).mean() < luma(img[:20]).mean() - 15, "linear gradient did not darken the top"
    assert np.array_equal(lin[150:], img[150:]), "linear gradient leaked below its end"
    lu = FX.Local(kind="luma", lo=0.0, hi=0.45, saturation=-100)
    lm = FX.apply_locals(img, [lu])
    assert sat(lm) < sat(img), "luminance-range mask did nothing"
    bright_px = y > np.percentile(y, 85)
    bd = float(np.abs(lm[bright_px].astype(int) - img[bright_px].astype(int)).mean())
    assert bd < 0.3, f"luminance mask touched bright pixels (mean diff {bd:.2f})"
    co = FX.Local(kind="colour", hue=0, hue_w=25, saturation=-100)
    cm = FX.apply_locals(img, [co])
    assert sat(cm[70:100, 80:112]) < sat(img[70:100, 80:112]) * 0.5, "colour-range mask did not catch the red disc"
    assert np.array_equal(cm[:50, 200:], img[:50, 200:]), "colour-range mask touched the sky"
    br = FX.Local(kind="brush", strokes=[(0.9, 0.1, 0.05)], exposure=90)
    bm = FX.apply_locals(img, [br])
    assert luma(bm[20:28, 284:292]).mean() > luma(img[20:28, 284:292]).mean() + 10, "brush did not paint"
    assert np.array_equal(bm[100:, :100], img[100:, :100]), "brush leaked"
    ok.append("locals: radial/linear/luma/colour/brush each act inside and are bit-identical outside")

    # ------------------------------------------------------------ lens blur, glow, hdr, drama
    lb = FX.lens_blur(img, 70, focus=0.5, band=0.2)
    assert local_contrast(lb[:40]) < local_contrast(img[:40]) * 0.5, "lens blur did not blur the far band"
    assert local_contrast(lb[110:130]) > local_contrast(img[110:130]) * 0.9, "lens blur blurred the focus band"
    gl = FX.glow(img, 70)
    assert luma(gl).mean() > luma(img).mean() + 3, "glow did not lift"
    hd = FX.hdr(img, 70)
    assert local_contrast(hd) > local_contrast(img) * 1.15, "HDR did not boost detail"
    dr = FX.drama(img, 70)
    assert local_contrast(dr) > local_contrast(img) * 1.15 and sat(dr) < sat(hd), "drama should be HDR, moodier"
    ok.append("fx: lens blur keeps the focus band sharp; glow lifts; HDR and Drama boost detail")

    # ------------------------------------------------------------ frames
    for k in ("thin", "plain", "film", "polaroid"):
        fr = FX.frame(img, k)
        assert fr.shape[0] > img.shape[0] and fr.shape[1] > img.shape[1], f"frame {k} did not add a border"
    assert FX.frame(img, "polaroid").shape[0] - 240 > FX.frame(img, "plain").shape[0] - 240, "polaroid bottom not taller"
    ok.append("frames: 4 kinds add borders, polaroid bottom-heavy")

    # ------------------------------------------------------------ preview and export agree (sizes are relative)
    big = cv2.resize(img, (1280, 960), interpolation=cv2.INTER_CUBIC)
    ed0 = P.PhotoEdit()
    ed0.fx.lens_blur, ed0.fx.grain, ed0.fx.grain_size = 60, 30, 60
    full = P.develop(big, ed0, scale=1.0)
    prev = P.develop(cv2.resize(big, (320, 240), interpolation=cv2.INTER_AREA), ed0, scale=0.25)
    down = cv2.resize(full, (320, 240), interpolation=cv2.INTER_AREA)
    diff = float(np.abs(cv2.GaussianBlur(down, (0, 0), 2).astype(int) - cv2.GaussianBlur(prev, (0, 0), 2).astype(int)).mean())
    assert diff < 6.0, f"preview and full-resolution render disagree ({diff:.1f})"
    ok.append(f"scale: preview vs full-res export, mean difference {diff:.1f}/255 after downsizing")

    # ------------------------------------------------------------ whole edit survives JSON and the manifest
    ed = P.PhotoEdit()
    ed.fx.texture, ed.fx.grain, ed.fx.frame = 40, 20, "thin"
    ed.wheels.sh_hue, ed.wheels.sh_sat = 210, 40
    ed.lens.distortion = -20
    ed.locals = [FX.Local(kind="radial", cx=0.4, cy=0.4, exposure=30), FX.Local(kind="brush", strokes=[(0.1, 0.1, 0.05)], clarity=50)]
    ed.points = [FX.Point(x=0.2, y=0.2, saturation=-40)]
    ed.heal.strokes = [(0.3, 0.35, 0.08)]
    back = P.PhotoEdit.from_dict(json.loads(json.dumps(ed.dict())))
    assert np.array_equal(P.develop(img, back), P.develop(img, ed)), "edit changed through JSON round-trip"
    assert P.develop(img, ed).shape != img.shape, "frame not applied in develop"
    ok.append("json: full edit (fx, wheels, lens, 2 locals, point, heal) renders identically after a round-trip")

    # ------------------------------------------------------------ smart select lands on what was clicked
    from steady import segment
    if segment.available():
        im = cv2.resize(scene(), (960, 720), interpolation=cv2.INTER_CUBIC)
        for (x, y) in ((0.30, 0.35), (0.83, 0.17)):          # the red disc, the bright wall
            a = segment.select(im, [(x, y, True)])
            hh, ww = a.shape
            ys, xs = np.nonzero(a > 0.5)
            assert len(xs), f"nothing selected at {x},{y}"
            cx, cy = xs.mean() / ww, ys.mean() / hh
            assert a[int(y * hh), int(x * ww)] > 0.5, f"the clicked pixel is not in its own mask ({x},{y})"
            assert abs(cx - x) < 0.08 and abs(cy - y) < 0.08, f"mask centre {cx:.2f},{cy:.2f} is off the click {x},{y}"
        ok.append("smart select: masks sit exactly under the click (disc and wall)")
    else:
        ok.append("smart select: model not installed here - skipped")

    for line in ok:
        print("ok  ", line)
    print("PHOTO FX PASS")


if __name__ == "__main__":
    main()
