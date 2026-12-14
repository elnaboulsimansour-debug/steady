"""Effect layers (fx_layers.py, fx_browser.py): keyframes and timing, order, hide, duplicate, person / background,
old projects and the copy older versions read, photos and videos use them, the Effects panel (tiles, layers,
EDIT box, keyframe diamonds, timing, Apply to) works, and every new word is in all 10 languages.
Prints LAYERS PASS."""
import json
import os
import sys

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


def scene(w=320, h=180):
    img = np.zeros((h, w, 3), np.uint8)
    img[:] = (120, 140, 160)
    cv2.circle(img, (w // 4, h // 2), h // 4, (40, 200, 90), -1)
    cv2.rectangle(img, (w // 2, h // 3), (w - 20, h - 20), (200, 60, 60), -1)
    return img


def main():
    from steady import fx as FX
    from steady import fx_layers as FL
    img = scene()

    # keyframes and timing
    L = FL.new_layer("vignette", 80)
    FL.set_key(L, "amount", 0.0, 0.0)
    FL.set_key(L, "amount", 2.0, 100.0)
    ok(FL.value(L, "amount", -1) == 0 and FL.value(L, "amount", 5) == 100 and 0 < FL.value(L, "amount", 1.0) < 100,
       "keyframes hold before and after, and ease in between")
    ok(FL.key_at(L, "amount", 2.0) and not FL.key_at(L, "amount", 1.0), "a keyframe is found at its time only")
    FL.drop_key(L, "amount", 2.0)
    ok(not FL.key_at(L, "amount", 2.0), "a keyframe can be removed")
    L = FL.new_layer("negative", 100)
    L.update(t0=1.0, t1=3.0, fin=0.5, fout=0.5)
    ok(FL.envelope(L, 0.5) == 0 and FL.envelope(L, 2.0) == 1 and 0 < FL.envelope(L, 1.2) < 1 and FL.envelope(L, 3.5) == 0,
       "timing: off before the start and after the end, fades in and out")
    off = FL.apply(img, [L], 15, 30.0, 0.5)
    on = FL.apply(img, [L], 60, 30.0, 2.0)
    ok(np.array_equal(off, img) and not np.array_equal(on, img), "a timed layer only shows inside its time")

    # order, hide, duplicate
    a = FL.new_layer("negative", 100)
    b = FL.new_layer("vignette", 100)
    ab = FL.apply(img, [a, b])
    ba = FL.apply(img, [b, a])
    ok(ab[2, 2].mean() < 60 and ba[2, 2].mean() > 150, "layers run top to bottom (the order changes the result)")
    hid = dict(FL.new_layer("negative", 100), on=False)
    ok(np.array_equal(FL.apply(img, [hid]), img), "a hidden layer does nothing")
    one = FL.apply(img, [FL.new_layer("vignette", 60)])
    two = FL.apply(img, [FL.new_layer("vignette", 60), FL.new_layer("vignette", 60)])
    ok(two.mean() < one.mean(), "a duplicated layer adds again")
    cp = FL.copy_layer(a)
    ok(cp["id"] != a["id"] and cp["key"] == a["key"], "a duplicate is a new layer with the same effect")

    # only the person / only the background
    m = np.zeros(img.shape[:2], np.uint8)
    m[:, : img.shape[1] // 2] = 255                       # the person is the left half
    P = dict(FL.new_layer("negative", 100), target=1)
    B = dict(FL.new_layer("negative", 100), target=2)
    op = FL.apply(img, [P], matte=lambda: m).astype(int)
    ob = FL.apply(img, [B], matte=lambda: m).astype(int)
    half = img.shape[1] // 2
    ok(np.abs(op[:, : half - 4] - img[:, : half - 4]).mean() > 50 and np.abs(op[:, half + 4:] - img[:, half + 4:]).max() <= 1,
       "Only the person: the person changes, the background doesn't")
    ok(np.abs(ob[:, half + 4:] - img[:, half + 4:]).mean() > 50 and np.abs(ob[:, : half - 4] - img[:, : half - 4]).max() <= 1,
       "Only the background: the background changes, the person doesn't")
    ok(np.array_equal(FL.apply(img, [P], matte=lambda: None), FL.apply(img, [dict(P, target=0)])),
       "without a cut-out yet, the effect shows on everything instead of failing")

    # old projects and older versions
    old = {"bloom": 40.0, "rays": 60.0, "rays.x": 20.0, "grain": 30.0, "grain_size": 70.0}
    lay = FL.from_fx(old)
    ok([x["key"] for x in lay] == [k for k in FX.ORDER if k in ("bloom", "rays", "grain")],
       "an old project's effects become layers in the old order")
    ok(np.array_equal(FL.apply(img, lay, 0, 30.0), FX.apply_stack(img, old, 0, 30.0)),
       "an old project looks exactly the same as layers")
    fl = FL.flat(lay)
    ok(fl["bloom"] == 40 and fl["rays"] == 60 and fl["rays.x"] == 20 and fl["grain_size"] == 70,
       "the copy for older versions carries strengths and settings")
    ok(not FX.active({k: v for k, v in fl.items() if "." in k}), "settings alone are not an effect")
    ok(FL.clean([{"key": "nope"}, {"key": "bloom", "amount": 30}, "junk"])[0]["key"] == "bloom",
       "unknown or broken layers (e.g. from a newer version) are skipped")

    # the video plan uses layers instead of the user's flat copy
    from steady.app import plan_from_settings  # noqa: F401  (import check)
    from steady.core import Plan
    ok("layers" in Plan.__dataclass_fields__, "the render plan carries the layers")

    # photos
    from steady import photo_fx as PF
    fx = PF.Effects()
    fx.extra = dict(FL.flat([a]), _layers=[a])
    ok(not np.array_equal(PF.effects(img, fx), img), "a photo renders its layers")
    fx2 = PF.Effects()
    fx2.extra = {"negative": 100.0}
    ok(not np.array_equal(PF.effects(img, fx2), img), "an old photo (flat effects) still renders")

    # the Effects panel
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from steady.fx_browser import FxPanel

    class Host:
        def __init__(self):
            self.layers, self.handle, self.asked, self.t = [], None, 0, 1.5

        def get_layers(self):
            return self.layers

        def set_layers(self, layers):
            self.layers = json.loads(json.dumps(layers))      # what the project saves

        def frame(self):
            return img

        def time_now(self):
            return self.t

        def duration(self):
            return 6.0

        def show_handle(self, h):
            self.handle = h

        def person_ready(self):
            return False

        def find_person(self):
            self.asked += 1

    host = Host()
    pnl = FxPanel(host, photo=False)
    pnl.resize(420, 900)
    pnl.show()
    app.processEvents()
    pnl.refresh_tiles(force=True)
    for _ in range(80):
        pnl._render_some()
    vis = [k for k, (b, *_r) in pnl.tiles.items() if not b.icon().isNull()]
    ok(len(vis) == len(pnl.tiles) and len(pnl.tiles) >= 75, f"every effect has a preview tile ({len(pnl.tiles)})")
    pnl.search.setText("pixel")
    app.processEvents()
    shown = [k for k, (b, *_r) in pnl.tiles.items() if b.isVisibleTo(pnl)]
    ok(set(shown) == {"pixel", "pixel_sort"}, f"search finds effects ({shown})")
    pnl.search.setText("")
    pnl.cats.setIndex(pnl.groups.index("Art"), emit=True)
    app.processEvents()
    shown = [k for k, (b, *_r) in pnl.tiles.items() if b.isVisibleTo(pnl)]
    ok(set(shown) == {k for k, _l, g, *_r in FX.EFFECTS if g == "Art"}, "categories filter the tiles")
    pnl.add("rays")
    pnl.add("spin_blur")
    ok([x["key"] for x in host.layers] == ["rays", "spin_blur"], "tapping tiles adds layers")
    ok(host.layers[0]["t0"] == 1.5, "a new effect starts at the playhead, like Edits")
    pnl.move(host.layers[1]["id"], -1)
    ok([x["key"] for x in host.layers] == ["spin_blur", "rays"], "layers reorder")
    pnl.duplicate(host.layers[1]["id"])
    ok(len(host.layers) == 3 and host.layers[2]["key"] == "rays", "duplicate")
    pnl.delete(host.layers[2]["id"])
    ok(len(host.layers) == 2, "delete")
    row = pnl.rows[0]
    row._toggle_on()
    ok(host.layers[0]["on"] is False, "hide")
    row = pnl.rows[0]
    row.edit.setChecked(True)
    app.processEvents()
    ok(row.box is not None and host.handle is not None, "EDIT opens the settings and shows the centre on the picture")
    ok(pnl.route_moved(0.2, 0.7) and host.layers[0]["p"]["x"] == 20.0 and host.layers[0]["p"]["y"] == 70.0,
       "dragging on the picture moves the effect's centre")
    row = pnl.rows[0]
    row._key("amount")
    ok(FL.key_at(host.layers[0], "amount", 1.5), "the strength diamond sets a keyframe at the playhead")
    row = pnl.rows[0]
    row.edit.setChecked(True)
    row.box.fx._key("x")
    ok(FL.key_at(host.layers[0], "x", 1.5), "a setting's diamond sets a keyframe")
    host.t = 3.0
    pnl._tick()
    row = pnl.rows[0]
    row.edit.setChecked(True)
    row.box.fx.put("x", 80.0)
    ok(len(host.layers[0]["kf"]["x"]) == 2, "moving a keyframed setting at another time adds a second keyframe")
    row.box._time("t1", 45)
    ok(host.layers[0]["t1"] == 4.5, "timing: End")
    row.box._time("t1", 60)
    ok(host.layers[0]["t1"] is None, "timing: all the way right = to the end")
    row.box._here("t0")
    ok(host.layers[0]["t0"] == 3.0, "Start here uses the playhead")
    row.box.target.setIndex(1, emit=True)
    app.processEvents()
    ok(host.layers[0]["target"] == 1 and host.asked == 1, "Only the person asks to find the person when it isn't there")
    pnl.clear()
    ok(host.layers == [] and pnl.empty.isVisibleTo(pnl), "Clear all")
    ph = FxPanel(Host(), photo=True)
    ok(not any(k in ph.tiles for k in FX.VIDEO_ONLY) and "grain" not in ph.tiles,
       "photos get every effect that works on a still")

    # translations
    import re
    need = set(FL.TARGETS)
    for f in ("steady/fx_browser.py", "steady/fx_ui.py", "steady/grade_panel.py"):
        src = open(os.path.join(ROOT, f), encoding="utf-8").read()
        for m_ in re.finditer(r'(?:QLabel|QPushButton|i18n\.t|row_label|setToolTip|setPlaceholderText|section)\(\s*((?:"[^"]*"\s*)+)', src):
            txt = "".join(re.findall(r'"([^"]*)"', m_.group(1)))
            if txt and "{" not in txt and not txt.startswith("QFrame"):
                need.add(txt)
    need |= {"Start", "End", "Fade in", "Fade out", "end", "Strength", "When the effect starts, from the start of the clip.",
             "When it stops. All the way right = the end of the clip.", "How long it takes to come in.",
             "How long it takes to go away.", "Remove every effect from this photo.", "Remove every effect from this clip."}
    loc = os.path.join(ROOT, "steady", "locales")
    for f in sorted(os.listdir(loc)):
        d = json.load(open(os.path.join(loc, f), encoding="utf-8"))
        low = {k.lower() for k in d}
        miss = sorted(x for x in need if x not in d and x.lower() not in low)
        ok(not miss, f"{f}: the Effects panel is translated" + (f" (missing {miss[:3]})" if miss else ""))
    print("LAYERS PASS", flush=True)
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
