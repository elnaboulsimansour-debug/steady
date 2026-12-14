"""Pro effects and effect settings (fx_pro.py, fx_ui.py): every effect runs with its defaults and with every setting
at its ends, the Area keeps the outside untouched, settings never switch an effect on by themselves, looks + user
settings merge correctly, lights are only found where there is a light, bloom keeps blacks black, Echo resets when
playback jumps, the settings box works (and dragging stores the point), and every new word is translated into all
10 languages. Prints FXPRO PASS."""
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
        os._exit(1)


def frame(w, h, light=True):
    y = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    x = np.linspace(0, 1, w, dtype=np.float32)[None, :]
    img = np.zeros((h, w, 3), np.float32)
    img[..., 0] = 0.35 + 0.25 * (1 - y)
    img[..., 1] = 0.40 + 0.15 * x
    img[..., 2] = 0.45 + 0.15 * y
    img = (img * 255).astype(np.uint8)
    cv2.rectangle(img, (0, int(h * 0.75)), (w, h), (8, 8, 8), -1)                 # a black ground
    cv2.circle(img, (w // 3, h // 2), min(w, h) // 7, (40, 160, 60), -1)             # something green
    if light:
        cv2.circle(img, (2 * w // 3, h // 3), max(2, min(w, h) // 40), (255, 255, 255), -1)
    rng = np.random.default_rng(3)
    return cv2.add(img, rng.integers(0, 10, img.shape, dtype=np.uint8))


def main():
    from steady import fx, fx_pro as PRO
    img = frame(640, 360)

    # 1. every effect, defaults, deterministic, fast enough
    slow = []
    for key in fx.KEYS:
        if key == "grain_size":
            continue
        t = time.time()
        a = fx.apply_stack(img, {key: 70}, 12, 30.0)
        dt = time.time() - t
        ok(a.shape == img.shape and a.dtype == np.uint8, f"{key}: runs, same size and type")
        if key != "echo":
            b = fx.apply_stack(img, {key: 70}, 12, 30.0)
            ok(np.array_equal(a, b), f"{key}: the same frame gives the same picture")
        if dt > 1.5:
            slow.append((key, round(dt, 2)))
    ok(not slow, "every effect renders a 640x360 frame in under 1.5 s" + (f" (slow: {slow})" if slow else ""))

    # 2. every setting at its ends and every choice
    n = 0
    for key in fx.KEYS:
        for spec in PRO.schema(key):
            name, kind = spec[0], spec[2]
            vals = range(len(spec[3])) if kind == "c" else ((0, 360) if kind == "h" else (spec[3], spec[4]))
            for v in vals:
                out = fx.apply_stack(img, {key: 80, f"{key}.{name}": float(v), f"{key}.area": 1.0 if name in PRO.AREA_NAMES[1:] else 0.0}, 7, 30.0)
                assert out.shape == img.shape
                n += 1
    ok(n > 300, f"every setting of every effect runs at both ends and every choice ({n} renders)")
    ok(set(PRO.PARAMS) <= set(fx.KEYS), "every effect with settings exists")
    for key, specs in PRO.PARAMS.items():
        names = [s[0] for s in specs]
        ok(len(names) == len(set(names)) and not set(names) & set(PRO.AREA_NAMES), f"{key}: settings have their own names")

    # 3. the Area: inside only changes the inside
    d = {"pixel": 100, "pixel.size": 80, "pixel.area": 1, "pixel.shape": 1, "pixel.ax": 50, "pixel.ay": 50,
         "pixel.aw": 30, "pixel.ah": 30, "pixel.feather": 0}
    out = fx.apply_stack(img, d, 0, 30.0).astype(np.int16)
    h, w = img.shape[:2]
    outside = np.ones((h, w), bool)
    outside[int(h * 0.3):int(h * 0.7), int(w * 0.3):int(w * 0.7)] = False
    diff = np.abs(out - img.astype(np.int16)).max(2)
    ok(diff[outside].max() <= 1 and diff[~outside].mean() > 2, "Area inside: only the shape is pixelated")
    d["pixel.area"] = 2
    out2 = fx.apply_stack(img, d, 0, 30.0).astype(np.int16)
    diff2 = np.abs(out2 - img.astype(np.int16)).max(2)
    core = np.zeros((h, w), bool)
    core[int(h * 0.4):int(h * 0.6), int(w * 0.4):int(w * 0.6)] = True
    ok(diff2[core].max() <= 1 and diff2[~outside].mean() < diff2[outside].mean(), "Area outside: the shape stays untouched")

    # 4. settings alone never switch an effect on; defaults == no settings
    ok(not fx.active({"rays.x": 30.0, "pixel.area": 1.0}), "settings alone don't count as an effect")
    a = fx.apply_stack(img, {"bloom": 60}, 0, 30.0)
    b = fx.apply_stack(img, {"bloom": 60, "bloom.size": 50.0, "bloom.thresh": 40.0, "bloom.warmth": 0.0}, 0, 30.0)
    ok(np.array_equal(a, b), "an effect without settings looks exactly like its defaults")
    from steady.app import merge_fx
    m = merge_fx({"bloom": 30}, {"bloom": 20, "bloom.size": 0.0, "rays.x": 12.0})
    ok(m.get("bloom") == 50 and m.get("bloom.size") == 0.0 and m.get("rays.x") == 12.0,
       "looks + your sliders add up, your settings are kept as they are (even 0)")

    # 5. lights: streaks and rays only where there is a light (or where you put one)
    flat = frame(640, 360, light=False)
    ok(np.array_equal(fx.apply_stack(flat, {"streak": 90}, 0, 30.0), flat), "no light in the shot: no anamorphic streak")
    ok(np.abs(fx.apply_stack(img, {"streak": 90}, 0, 30.0).astype(int) - img).max() > 20, "a real light gets a streak")
    picked = fx.apply_stack(flat, {"rays": 90, "rays.src": 1, "rays.x": 70, "rays.y": 20}, 0, 30.0)
    ok(np.abs(picked.astype(int) - flat).max() > 20, "Pick a spot: rays come from where you put the light")

    # 6. bloom, mist and halation keep blacks black
    for key in ("bloom", "mist", "halation"):
        out = fx.apply_stack(img, {key: 100}, 0, 30.0)
        ground = out[int(h * 0.9):, : int(w * 0.25)].astype(np.float32).mean()
        ok(ground < 25, f"{key}: the black ground stays dark ({ground:.1f})")

    # 7. echo resets when playback jumps
    from steady import fx_pro
    fx_pro._ECHO.update(acc=None, i=None, shape=None, out=None)
    a0 = fx.apply_stack(img, {"echo": 90}, 100, 30.0)
    ok(np.array_equal(a0, img), "Echo: the first frame after a jump is the frame itself")
    moved = np.roll(img, 40, axis=1)
    a1 = fx.apply_stack(moved, {"echo": 90}, 101, 30.0)
    ok(not np.array_equal(a1, moved), "Echo: the next frame carries a trail")
    a2 = fx.apply_stack(moved, {"echo": 90}, 500, 30.0)
    ok(np.array_equal(a2, moved), "Echo: a jump starts clean again")

    # 8. the settings box
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from steady.fx_ui import FxSettings
    store = {}
    for key in fx.KEYS:
        if key == "grain_size":
            continue
        box = FxSettings(key, lambda: store, lambda nme, v, k=key: store.__setitem__(f"{k}.{nme}", v),
                         lambda: None, None)
        assert set(box.ctrls) == {s[0] for s in PRO.schema(key)}
    ok(True, "a settings box builds for every effect")
    store.clear()
    box = FxSettings("spin_blur", lambda: store, lambda nme, v: store.__setitem__("spin_blur." + nme, v), store.clear)
    ok(box.handle() is not None, "an effect with a centre shows a handle on the picture")
    box.moved(0.25, 0.75)
    ok(store.get("spin_blur.x") == 25.0 and store.get("spin_blur.y") == 75.0, "dragging the handle stores the centre")
    store["spin_blur.area"] = 1.0
    box.load()
    box.moved(0.6, 0.4)
    ok(store.get("spin_blur.ax") == 60.0 and store.get("spin_blur.ay") == 40.0, "with an Area, dragging moves the area")
    box._reset()
    ok(not store, "Reset settings clears them")
    app.processEvents()

    # 9. every new word in all 10 languages
    need = set()
    for _k, label, grp, _v, tip in fx.EFFECTS:
        need |= {label, grp, tip}
    for key in fx.KEYS:
        for spec in PRO.schema(key):
            need |= {spec[1], spec[-1]}
            if spec[2] == "c":
                need |= set(spec[3])
    need |= {"EDIT", "RESET SETTINGS", "Open this effect's settings: position, size, angle, colour, speed and where it shows.",
             "Put this effect's settings back to how they started."}
    from steady import whatsnew
    need |= {x for _i, a, b in whatsnew.NOTES for x in (a, b)}
    loc = os.path.join(ROOT, "steady", "locales")
    for f in sorted(os.listdir(loc)):
        d = json.load(open(os.path.join(loc, f), encoding="utf-8"))
        low = {k.lower() for k in d}
        miss = sorted(x for x in need if x not in d and x.lower() not in low)
        ok(not miss, f"{f}: every effect, setting and choice is translated" + (f" (missing {miss[:3]})" if miss else ""))
    print("FXPRO PASS", flush=True)
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
