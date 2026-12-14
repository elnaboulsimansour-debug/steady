"""Creative pack: the new effects (collage, pixel art, colour splash, highlights only, mirror, zoom pulse, beat flash),
the "Big word" captions (English and Arabic), the two new text presets, and that every effect, group, caption style
and preset name is translated into all 10 languages. Prints CREATIVE PASS."""
import json
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

import cv2  # noqa: E402
import numpy as np  # noqa: E402


def ok(cond, what):
    print(("ok   " if cond else "FAIL ") + what, flush=True)
    if not cond:
        sys.stdout.flush()
        sys.exit(1)


def frame(w, h):
    """A test frame: a pale sky gradient, a saturated red disc, a bright highlight and some texture."""
    y = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    x = np.linspace(0, 1, w, dtype=np.float32)[None, :]
    img = np.zeros((h, w, 3), np.float32)
    img[..., 0] = 0.62 + 0.18 * (1 - y)          # a pale, mostly grey sky (like most real skies)
    img[..., 1] = 0.58 + 0.10 * x
    img[..., 2] = 0.52 + 0.10 * y
    img = (img * 255).astype(np.uint8)
    cv2.circle(img, (w // 3, h // 2), min(w, h) // 6, (30, 30, 220), -1)
    cv2.circle(img, (2 * w // 3, h // 3), min(w, h) // 20, (255, 255, 255), -1)
    rng = np.random.default_rng(3)
    return cv2.add(img, rng.integers(0, 12, img.shape, dtype=np.uint8))


def main():
    from steady import fx, creative
    new = [e[0] for e in creative.EFFECTS]
    ok(all(k in fx.KEYS and k in fx.FUNCS and k in fx.ORDER for k in new), "all 7 new effects are in the effect stack")
    ok(fx.VIDEO_ONLY >= {"pulse", "flash"} and not ({"collage", "pixel", "splash", "isolate", "mirror"} & fx.VIDEO_ONLY),
       "zoom pulse and beat flash are video-only; the rest work on photos too")
    worst = 0.0
    for (w, h) in ((1920, 1080), (1080, 1920)):
        img = frame(w, h)
        for k in new:
            ok(fx.apply_stack(img, {k: 0}, 3, 30.0) is img, f"{k} at 0 changes nothing ({w}x{h})")
            for a in (25, 60, 100):
                t0 = time.time()
                out = fx.apply_stack(img, {k: a}, 7, 30.0)
                worst = max(worst, time.time() - t0)
                if out.shape != img.shape or out.dtype != np.uint8:
                    ok(False, f"{k} {a}: shape/type kept")
                again = fx.apply_stack(img, {k: a}, 7, 30.0)
                if not np.array_equal(out, again):
                    ok(False, f"{k} {a}: the same frame gives the same picture (preview = export)")
            if k not in ("pulse", "flash"):
                ok(not np.array_equal(fx.apply_stack(img, {k: 80}, 7, 30.0), img), f"{k} visibly changes the picture ({w}x{h})")
    ok(worst < 1.0, f"every effect renders a 1080p frame in under a second (slowest {worst * 1000:.0f} ms)")
    img = frame(1280, 720)
    on = fx.apply_stack(img, {"flash": 100}, 0, 30.0)
    off = fx.apply_stack(img, {"flash": 100}, 20, 30.0)          # 0.67 s: between flashes
    ok(on.mean() > img.mean() + 60 and abs(off.astype(int).mean() - img.mean()) < 2, "beat flash: white on the beat, gone between")
    ok(not np.array_equal(fx.apply_stack(img, {"pulse": 100}, 0, 30.0), img)
       and np.array_equal(fx.apply_stack(img, {"pulse": 100}, 14, 30.0), img), "zoom pulse punches in on the beat, rests before the next")
    sp = fx.apply_stack(img, {"splash": 100}, 0, 30.0)
    hsv = cv2.cvtColor(sp, cv2.COLOR_BGR2HSV)
    red = hsv[img.shape[0] // 2, img.shape[1] // 3]
    sky = hsv[20, img.shape[1] - 20]
    ok(red[1] > 120 and sky[1] < 25, "colour splash keeps the red disc and drains the sky")
    iso = fx.apply_stack(img, {"isolate": 90}, 0, 30.0)
    ok(iso.mean() < img.mean() * 0.4 and iso[img.shape[0] // 3, 2 * img.shape[1] // 3].min() > 200,
       "highlights only: the frame goes dark, the bright spot stays")

    # captions: "Big word" draws for English and Arabic, and shows the big word bigger than the small ones
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from steady import theme, titles, captions_fx
    from steady.project import TextItem
    theme.load_fonts()
    ok("big" in captions_fx.STYLES and len(captions_fx.STYLES) == len(captions_fx.LABELS), "Big word is a caption style")
    base = np.zeros((1920, 1080, 3), np.uint8)
    for text, words in (("That's why I was surprised", [("That's", 0, .3), ("why", .3, .6), ("I", .6, .8),
                                                         ("was", .8, 1.1), ("surprised", 1.1, 1.8)]),
                        ("وهذا اللي فاجأني كثير", [("وهذا", 0, .3), ("اللي", .3, .6), ("فاجأني", .6, 1.2), ("كثير", 1.2, 1.6)])):
        it = TextItem(text=text, start=0.0, dur=3.0)
        it.kstyle = "big"
        it.words = captions_fx.attach_words(text, words, 0.0)
        out = titles.overlay(base.copy(), [it], 1.5)
        ok(out.any(), f"Big word draws: {text[:12]}...")
        col = out.max(axis=2) > 0
        rows = np.where(col.any(axis=1))[0]
        ok(rows.size and rows.max() - rows.min() > 1920 * 0.04, "the big word is set large")
    keys = [k for k, _l, _d in titles.PRESETS]
    ok({"purple_pop", "lime_pop"} <= set(keys), "Purple pop and Lime pop presets exist")

    # every new name is translated
    need = set()
    for _k, label, grp, _v, tip in fx.EFFECTS:
        need |= {label, grp, tip}
    need |= set(captions_fx.LABELS) | {lab for _k, lab, _d in titles.PRESETS}
    from steady import whatsnew
    need |= {x for _i, a, b in whatsnew.NOTES for x in (a, b)}
    loc = os.path.join(ROOT, "steady", "locales")
    for f in sorted(os.listdir(loc)):
        d = json.load(open(os.path.join(loc, f), encoding="utf-8"))
        miss = sorted(x for x in need if x not in d)
        ok(not miss, f"{f}: every effect, group, caption style, preset and What's new note is translated" + (f" (missing {miss[:3]})" if miss else ""))
    print("CREATIVE PASS", flush=True)


if __name__ == "__main__":
    main()
