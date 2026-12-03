"""Looks, effects, grain, transitions, clip moves, portrait blur and the command palette.

  python tests_fx.py      -> FX PASS"""
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from steady import fx, looks  # noqa: E402
from steady.grade import Grade, apply_grade  # noqa: E402


def img(w=960, h=540):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    b = (xx / w * 200 + 20)
    g = (yy / h * 180 + 40)
    r = 120 + 60 * np.sin(xx / 40) * np.cos(yy / 50)
    out = np.dstack([b, g, r]).clip(0, 255).astype(np.uint8)
    cv2.circle(out, (w // 2, h // 2), h // 5, (240, 240, 250), -1)
    return out


def main():
    ok = []
    base = img()
    # ---------------------------------------------------------------- grain: fine, mean-preserving, alive
    flat = np.full((1080, 1920, 3), 128, np.uint8)
    g0 = fx.grain(flat, 50, 30, 0).astype(np.float32)
    g1 = fx.grain(flat, 50, 30, 1).astype(np.float32)
    d = g0[..., 1] - 128
    assert abs(d.mean()) < 0.6, f"grain shifts brightness ({d.mean():.2f})"
    assert 4 < d.std() < 14, f"grain strength off ({d.std():.2f})"
    # correlation length: neighbours 4 px apart must be nearly independent (no blotches)
    c4 = np.corrcoef(d[:, :-4].ravel(), d[:, 4:].ravel())[0, 1]
    assert c4 < 0.35, f"grain is blotchy (corr at 4 px = {c4:.2f})"
    assert np.abs(g0 - g1).mean() > 2, "grain does not change between video frames"
    # midtone-weighted: almost nothing in pure black / white
    blk = fx.grain(np.zeros((400, 400, 3), np.uint8), 80, 30).astype(np.float32)
    assert blk.std() < 3, "grain is too strong in the blacks"
    # preview vs export: same look at different sizes (relative particle size)
    small = fx.grain(cv2.resize(flat, (480, 270)), 50, 30).astype(np.float32)[..., 1] - 128
    assert abs(small.std() - d.std()) < 3, "preview and export grain strength differ"
    ok.append(f"GRAIN: std {d.std():.1f}, corr@4px {c4:.2f}, changes per frame, quiet in blacks")
    # ---------------------------------------------------------------- every effect does something
    for key in fx.KEYS:
        if key == "grain_size":
            continue
        for i in (0, 1, 2, 3, 5):
            out = fx.apply_stack(base, {key: 70}, i)
            dd = np.abs(out.astype(np.int16) - base)
            if dd.mean() > 0.3 or (dd.max() > 40 and (dd > 10).sum() > 50):
                break
        else:
            raise AssertionError(f"effect {key} does nothing")
        assert out.shape == base.shape and out.dtype == np.uint8
    ok.append(f"EFFECTS: all {len(fx.KEYS) - 1} change the picture")
    # ---------------------------------------------------------------- looks: distinct, strength scales
    means = {}
    for n in looks.NAMES:
        o = looks.apply_preview(base, n)
        means[n] = o.reshape(-1, 3).mean(0)
        half = apply_grade(base, looks.grade_for(n, 50))
        full = apply_grade(base, looks.grade_for(n, 100))
        dh = np.abs(half.astype(np.int16) - base).mean()
        dfull = np.abs(full.astype(np.int16) - base).mean()
        assert dh < dfull + 0.5, f"{n}: 50% is not gentler than 100%"
    vals = np.array(list(means.values()))
    dist = np.sqrt(((vals[:, None] - vals[None]) ** 2).sum(-1))
    np.fill_diagonal(dist, 99)
    assert dist.min() > 0.4, "two looks are practically identical"
    assert len(looks.NAMES) >= 25
    ok.append(f"LOOKS: {len(looks.NAMES)} looks, all distinct, strength scales from neutral")
    # ---------------------------------------------------------------- grade extras
    g = Grade(curve=50, greens=-60, sh_sat=60, sh_hue=200, hi_sat=40, hi_hue=40)
    assert g.active() and np.abs(apply_grade(base, g).astype(np.int16) - base).mean() > 3
    ok.append("GRADE: film curve, greens and split-tone hues work")
    # ---------------------------------------------------------------- portrait blur keeps the subject sharp
    a = np.zeros(base.shape[:2], np.float32)
    cv2.circle(a, (480, 270), 108, 1.0, -1)
    tex = base.copy()
    tex[(np.indices(base.shape[:2]).sum(0) // 6) % 2 == 1] //= 3          # a fine checker: real detail to defocus
    base_t = tex
    pb = fx.background_blur(base_t, a, 80)
    lap = lambda im: cv2.Laplacian(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), cv2.CV_32F)
    inside_keep = np.abs(lap(pb)[230:310, 440:520] - lap(base_t)[230:310, 440:520]).mean()
    out_soft = lap(pb)[20:120, 20:200].std() < lap(base_t)[20:120, 20:200].std() * 0.6
    assert inside_keep < 2.0 and out_soft, "portrait blur did not keep the subject / soften the background"
    ok.append("PORTRAIT: subject sharp, background defocused")
    # ---------------------------------------------------------------- transitions and moves
    from steady.join import TRANS_LABELS, TRANS_TYPES, XF
    assert len(TRANS_TYPES) == len(TRANS_LABELS) and all(t in XF for t in TRANS_TYPES) and len(TRANS_TYPES) >= 50
    from steady.core import CLIP_ANIM_LABELS, CLIP_ANIMS, _kenburns
    assert len(CLIP_ANIMS) == len(CLIP_ANIM_LABELS) >= 20
    for k in CLIP_ANIMS[1:]:
        f = [_kenburns(base, (k, 0, 60), i) for i in (0, 10, 40)]
        assert any(np.abs(f[a_].astype(np.int16) - f[b_]).mean() > 0.5 for a_, b_ in ((0, 1), (1, 2), (0, 2))), k
    from steady.titles import ANIM_LABELS, ANIMS
    assert len(ANIMS) == len(ANIM_LABELS) >= 22
    ok.append(f"MOTION: {len(TRANS_TYPES)} transitions, {len(CLIP_ANIMS) - 1} clip moves, {len(ANIMS) - 1} title animations")
    # ---------------------------------------------------------------- the palette
    from steady.palette import score
    assert score("grn", "Film grain") > 0 and score("xyz", "Film grain") == 0
    assert score("grain", "Film grain") > score("grain", "Background drain")
    ok.append("PALETTE: fuzzy search ranks real matches first")
    for line in ok:
        print("ok  ", line)
    print("FX PASS")


if __name__ == "__main__":
    main()
