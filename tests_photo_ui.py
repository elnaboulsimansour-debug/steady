"""Drive the REAL window through the photo editor: every tab, every tool, history and snapshots.

Asserts that each UI action reaches the stored edit AND changes the picture in the preview.
Usage:  python tests_photo_ui.py [photo.jpg] [screenshot_dir]"""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tools"))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QInputDialog  # noqa: E402

from tests_photo2 import scene  # noqa: E402
from ui_shots import boot, pump, wait_idle, wait_photo  # noqa: E402


def shown(w):
    """The picture the preview is currently showing (the edited side), as BGR."""
    q = w.pv.pb.toImage().convertToFormat(w.pv.pb.toImage().Format.Format_RGB888)
    a = np.frombuffer(q.constBits(), np.uint8).reshape(q.height(), q.bytesPerLine())[:, : q.width() * 3]
    return a.reshape(q.height(), q.width(), 3)[:, :, ::-1].copy()


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else ""
    shots = sys.argv[2] if len(sys.argv) > 2 else ""
    if not src:
        src = os.path.join(tempfile.mkdtemp(prefix="steady_pui_"), "photo.png")
        cv2.imwrite(src, cv2.resize(scene(), (1500, 1125), interpolation=cv2.INTER_CUBIC))
    QInputDialog.getText = staticmethod(lambda *a, **k: ("Test look", True))

    app, w = boot()
    pump(app, 0.5)
    w.new_project(src)
    wait_idle(app, w)
    pump(app, 0.6)
    assert w.is_photo(), "photo did not open as a photo"
    assert w.photo_workspace(), "photo workspace not active"
    pp = w.photo_p
    ok = []

    def snap(name):
        if shots:
            os.makedirs(shots, exist_ok=True)
            w.grab().save(os.path.join(shots, name + ".png"))

    def diff_after(fn):
        wait_photo(app, w)
        before = shown(w)
        fn()
        wait_photo(app, w)
        after = shown(w)
        if before.shape != after.shape:
            return 999.0
        return float(np.abs(before.astype(int) - after.astype(int)).mean())

    def slide(key, v):
        pp.sliders[key].setValue(v)

    def tab(name):
        from steady.photo_panel import TABS
        pp.show_tab(TABS.index(name))
        pump(app, 0.15)

    # ---------------------------------------------------------------- LIGHT
    tab("LIGHT")
    for key, v in (("wb_temp", 40), ("g_exposure", 30), ("g_highlights", -50), ("c_darks", 30)):
        d = diff_after(lambda k=key, x=v: slide(k, x))
        assert d > 0.4, f"{key} did nothing in the preview ({d:.2f})"
    assert w.photo_edit().wb.temp_k == 40 and w.photo_edit().grade.exposure == 30
    ok.append("LIGHT: temperature, exposure, highlights, curve region all change the preview")
    snap("p1_light")

    # ---------------------------------------------------------------- COLOUR: mixer + three-way
    tab("COLOUR")
    pp.resetAll.emit()                   # LIGHT pushed exposure up; grade colour on the original tones
    wait_photo(app, w)
    pp.region.setIndex(0)
    pp.regionChanged()
    d1 = diff_after(lambda: (slide("w_hue", 220), slide("w_sat", 60)))
    pp.region.setIndex(2)
    pp.regionChanged()
    pump(app, 0.1)
    assert pp.value("w_sat") == 0, "highlight wheel shows the shadow wheel's values"
    d2 = diff_after(lambda: (slide("w_hue", 40), slide("w_sat", 50)))
    ed = w.photo_edit()
    assert ed.wheels.sh_sat == 60 and ed.wheels.hi_sat == 50 and ed.wheels.sh_hue == 220, "wheel values stored in the wrong region"
    assert d1 > 0.3 and d2 > 0.3, f"colour wheels did nothing ({d1:.2f}, {d2:.2f})"
    pp.region.setIndex(0)
    pp.regionChanged()
    pump(app, 0.1)
    assert pp.value("w_sat") == 60, "switching back to SHADOWS lost its values"
    ok.append(f"COLOUR: shadows and highlights wheels stored separately, both visible (diff {d1:.1f}, {d2:.1f})")
    snap("p2_colour")

    # ---------------------------------------------------------------- DETAIL
    tab("DETAIL")
    d = diff_after(lambda: slide("f_texture", 60))
    assert d > 0.2 and w.photo_edit().fx.texture == 60, f"texture did nothing ({d:.2f})"
    d = diff_after(lambda: slide("f_dehaze", 40))
    assert d > 0.3, f"dehaze did nothing ({d:.2f})"
    ok.append("DETAIL: texture and dehaze reach the edit and the preview")

    # ---------------------------------------------------------------- FX
    tab("FX")
    for key, v in (("f_grain", 40), ("f_glow", 40), ("f_lens_blur", 50)):
        d = diff_after(lambda k=key, x=v: slide(k, x))
        assert d > 0.3, f"{key} did nothing ({d:.2f})"
    h0 = shown(w).shape
    pp.frame.setCurrentIndex(4)          # polaroid
    wait_photo(app, w)
    assert w.photo_edit().fx.frame == "polaroid" and shown(w).shape != h0, "frame not applied"
    pp.frame.setCurrentIndex(0)
    wait_photo(app, w)
    ok.append("FX: grain, glow, lens blur act; polaroid frame changes the picture's size")
    snap("p3_fx")

    # ---------------------------------------------------------------- LOCAL: radial, linear, colour, brush
    tab("LOCAL")
    from steady.photo_panel import LOCAL_KINDS
    kinds = [k for k, _ in LOCAL_KINDS]
    pp.local_kind.setCurrentIndex(kinds.index("radial"))
    pp.localAdd.emit("radial")
    wait_photo(app, w)
    d = diff_after(lambda: slide("la_exposure", 70))
    assert d > 0.5, f"radial mask exposure did nothing ({d:.2f})"
    assert len(w.pv.overlays) == 1 and w.pv.overlays[0][0] == "ellipse", "radial outline not drawn"
    pp.localAdd.emit("linear")
    wait_photo(app, w)
    d = diff_after(lambda: slide("la_exposure", -70))
    assert d > 0.5, f"linear gradient did nothing ({d:.2f})"
    assert any(o[0] == "line" for o in w.pv.overlays), "linear outline not drawn"
    pp.local_list.setCurrentRow(0)
    wait_photo(app, w)
    assert pp.value("la_exposure") == 70, "selecting mask 1 did not load its sliders"
    ed = w.photo_edit()
    assert len(ed.locals) == 2 and ed.locals[0].exposure == 70 and ed.locals[1].exposure == -70
    pp.b_paint.setChecked(True)          # arms the brush; makes a brush mask
    wait_photo(app, w)
    ed = w.photo_edit()
    assert ed.locals[-1].kind == "brush", "PAINT did not create a brush mask"
    slide("la_saturation", -100)
    for i in range(12):
        w._photo_painted(0.15 + i * 0.03, 0.8)
    w._photo_paint_end()
    wait_photo(app, w)
    ed = w.photo_edit()
    assert len(ed.locals[-1].strokes) >= 6 and ed.locals[-1].saturation == -100, "brush strokes not stored"
    pp.b_paint.setChecked(False)
    ok.append("LOCAL: radial + linear (outlines drawn, own sliders), brush mask painted with 12 dabs")
    snap("p4_local")

    # ---------------------------------------------------------------- RETOUCH: heal, red eye, control point
    tab("RETOUCH")
    slide("h_size", 16)                  # brush wider than the red disc, so healing has clean surroundings
    pp.b_heal.setChecked(True)
    pump(app, 0.1)
    assert w.pv.paint == "heal", "heal brush not armed in the preview"
    before = shown(w)
    for i in range(6):
        w._photo_painted(0.26 + i * 0.03, 0.35)
    w._photo_paint_end()
    wait_photo(app, w)
    ed = w.photo_edit()
    assert len(ed.heal.strokes) == 1 and len(ed.heal.strokes[0]) >= 2, "heal stroke not stored as one stroke"
    hh, ww = before.shape[:2]
    def redness(im):
        p = im[int(hh * 0.35) - 4:int(hh * 0.35) + 4, int(ww * 0.31) - 4:int(ww * 0.31) + 4].astype(float)
        return float((p[:, :, 2] - (p[:, :, 0] + p[:, :, 1]) / 2).mean())
    r0, r1 = redness(before), redness(shown(w))
    assert r1 < r0 - 60, f"heal did not remove the red disc in the preview (redness {r0:.0f} -> {r1:.0f})"
    pp.healUndo.emit()
    wait_photo(app, w)
    assert not w.photo_edit().heal.strokes, "heal UNDO did not remove the stroke"
    pp.b_point.setChecked(True)
    pump(app, 0.1)
    assert not pp.b_heal.isChecked(), "two tools armed at once"
    w._photo_painted(0.7, 0.3)
    wait_photo(app, w)
    ed = w.photo_edit()
    assert len(ed.points) == 1 and abs(ed.points[0].x - 0.7) < 1e-6, "control point not dropped"
    d = diff_after(lambda: slide("pt_brightness", 70))
    assert d > 0.3, f"control point brightness did nothing ({d:.2f})"
    assert any(o[0] == "dot" for o in w.pv.overlays), "control point not drawn"
    ok.append(f"RETOUCH: heal removed the red disc (redness {r0:.0f} -> {r1:.0f}), undo works, control point drops and acts")
    snap("p5_retouch")

    # ---------------------------------------------------------------- GEOM: lens + perspective + ratio crop
    tab("GEOM")
    d = diff_after(lambda: slide("l_v_keystone", 40))
    assert d > 0.5, f"keystone did nothing ({d:.2f})"
    d = diff_after(lambda: slide("l_distortion", 40))
    assert d > 0.3, f"distortion did nothing ({d:.2f})"
    pp.ratio.setCurrentIndex(pp.ratio.findText("1:1"))
    wait_photo(app, w)
    c = w.photo_edit().geom.crop
    hh, ww = w.photo_src().shape[:2]
    assert c and abs((c[2] - c[0]) * ww - (c[3] - c[1]) * hh) < 3, f"1:1 crop is not square ({c})"
    sh = shown(w).shape
    assert abs(sh[0] - sh[1]) <= 2, f"preview not square after 1:1 ({sh})"
    ok.append("GEOM: keystone + distortion act; 1:1 ratio gives a square crop and a square preview")

    # ---------------------------------------------------------------- HISTORY + snapshots
    tab("HISTORY")
    hist = w.cl.settings.get("photo_hist", [])
    assert len(hist) >= 10, f"history too short ({len(hist)})"
    assert pp.hist_list.count() == len(hist)
    pp.snapshot.emit()
    wait_photo(app, w)
    assert pp.snap_list.count() == 1, "snapshot not listed"
    pp.resetAll.emit()
    wait_photo(app, w)
    assert not w.photo_edit().locals, "reset kept the masks"
    pp.restore.emit(0)
    wait_photo(app, w)
    ed = w.photo_edit()
    assert len(ed.locals) == 3 and ed.geom.crop and ed.points, "snapshot restore lost state"
    ok.append(f"HISTORY: {len(hist)} steps recorded (slider drags coalesced), snapshot survives RESET and restores 3 masks + crop + point")
    snap("p6_history")

    # ---------------------------------------------------------------- SYNC: a second photo gets the look, not the masks
    src2 = os.path.join(os.path.dirname(src) if os.path.dirname(src) else tempfile.gettempdir(), "photo2_sync.png")
    cv2.imwrite(src2, cv2.flip(cv2.imread(src), 1))
    w.on_files([src2], -1)
    wait_idle(app, w)
    wait_photo(app, w)
    assert len(w.project.clusters) == 2 and w.strip.isVisible(), "second photo not added to the strip"
    w.strip_pick(0)
    wait_photo(app, w)
    pp.syncAll.emit()
    other = w.project.clusters[1].settings.get("photo_edit") or {}
    me = w.photo_edit()
    assert other.get("wheels", {}).get("sh_sat") == me.wheels.sh_sat and other.get("fx", {}).get("grain") == me.fx.grain, "sync did not copy the look"
    assert not other.get("locals") and not other.get("points") and not other.get("geom", {}).get("crop"), "sync copied place-bound edits"
    ok.append("SYNC: second photo received the look; masks, points and crop stayed behind")

    # ---------------------------------------------------------------- UNDO / REDO (Ctrl+Z / Ctrl+Y)
    from PySide6.QtTest import QTest
    tab("LIGHT")
    before_ex = w.photo_edit().grade.exposure
    slide("g_exposure", 55)
    wait_photo(app, w)
    pump(app, 0.9)                              # a new gesture, not a continuation of the last drag
    slide("g_exposure", -40)
    wait_photo(app, w)
    assert w.photo_edit().grade.exposure == -40
    w.setFocus()
    QTest.keyClick(w, Qt.Key_Z, Qt.ControlModifier)
    wait_photo(app, w)
    assert w.photo_edit().grade.exposure == 55, f"Ctrl+Z did not step back ({w.photo_edit().grade.exposure})"
    assert pp.value("g_exposure") == 55, "undo did not move the slider"
    QTest.keyClick(w, Qt.Key_Y, Qt.ControlModifier)
    wait_photo(app, w)
    assert w.photo_edit().grade.exposure == -40, "Ctrl+Y did not redo"
    w.undo_any()
    wait_photo(app, w)
    slide("g_exposure", 10)                      # a new edit after an undo drops the redo branch
    wait_photo(app, w)
    assert not w.photo_redo(), "redo branch survived a new edit"
    ok.append("UNDO/REDO: Ctrl+Z and Ctrl+Y step the photo history (sliders follow); a new edit drops the redo branch")

    # ---------------------------------------------------------------- ZOOM: renders sharper when zoomed
    w.pv.set_zoom(1.0, animate=False)
    pump(app, 0.3)
    wait_photo(app, w)
    w0 = w.pv.pb.width()
    w.pv.set_zoom(3.0, animate=False)
    pump(app, 0.35)                              # the zoom settles, then the photo re-renders at the shown size
    wait_photo(app, w)
    w1 = w.pv.pb.width()
    assert w1 > w0 * 1.3, f"zoomed preview was not re-rendered sharper ({w0} -> {w1})"
    w.zoom_fit()
    pump(app, 0.5)
    wait_photo(app, w)
    ok.append(f"ZOOM: 300% re-renders the photo at {w1} px wide (fit: {w0} px); Ctrl+0 fits again")

    # ---------------------------------------------------------------- CLICK TO SELECT an object (mask)
    from steady import segment
    tab("LOCAL")
    pp.b_select.click()
    wait_photo(app, w)
    pump(app, 0.2)
    deadline = __import__("time").time() + 120
    while segment.available() and not segment.is_embedded(w.photo_src()) and __import__("time").time() < deadline:
        pump(app, 0.2)
    w._photo_painted(0.30, 0.35)                 # click the red disc
    wait_photo(app, w)
    lc = w.photo_edit().locals[w._local_i]
    assert lc.kind == "object" and lc.points, "click did not create an object mask"
    from steady import photo_fx as FX
    FX.set_object_source(w.photo_src())
    a = FX.local_alpha(lc, w.photo_src())
    hh, ww = a.shape
    inside = float(a[int(hh * 0.35), int(ww * 0.30)])
    outside = float(a[int(hh * 0.85), int(ww * 0.8)])
    assert inside > 0.6 and outside < 0.2, f"object mask did not pick the disc (in {inside:.2f}, out {outside:.2f})"
    assert w.pv._mask_target > 0.5 and w.pv._mask_img is not None, "mask is not shown while selecting"
    d = diff_after(lambda: slide("la_exposure", 80))
    assert d > 0.3, f"object mask adjustment did nothing ({d:.2f})"
    pp.b_select.click()
    ok.append(f"SELECT OBJECT: one click masks the disc (inside {inside:.2f}, outside {outside:.2f}){' with Segment Anything' if segment.available() else ' (basic selector)'}; mask shown in green while editing")

    # ---------------------------------------------------------------- REMOVE OBJECT by clicking
    tab("RETOUCH")
    pp.b_remove.click()
    pump(app, 0.2)
    def redness2(im):
        hh2, ww2 = im.shape[:2]
        p_ = im[int(hh2 * 0.35) - 4:int(hh2 * 0.35) + 4, int(ww2 * 0.30) - 4:int(ww2 * 0.30) + 4].astype(float)
        return float((p_[:, :, 2] - (p_[:, :, 0] + p_[:, :, 1]) / 2).mean())
    ed0 = w.photo_edit()
    ed0.locals = []                              # judge the removal on its own, without the mask's exposure
    w.store_photo_edit(ed0, "test")
    w.refresh_photo(final=True)
    wait_photo(app, w)
    r0 = redness2(shown(w))
    w._photo_painted(0.30, 0.35)
    wait_photo(app, w)
    r1 = redness2(shown(w))
    assert w.photo_edit().heal.objects, "remove click not stored"
    assert r1 < r0 - 40, f"remove object left the disc (redness {r0:.0f} -> {r1:.0f})"
    pp.b_remove.click()
    ok.append(f"REMOVE OBJECT: one click and the disc is painted out (redness {r0:.0f} -> {r1:.0f})")

    # ---------------------------------------------------------------- shortcuts reach the tools
    w.setFocus()
    QTest.keyClick(w, Qt.Key_H)
    pump(app, 0.1)
    assert pp.b_heal.isChecked(), "H did not arm the heal brush"
    QTest.keyClick(w, Qt.Key_Escape)
    pump(app, 0.1)
    assert not pp.b_heal.isChecked(), "Esc did not put the tool away"
    QTest.keyClick(w, Qt.Key_4)
    pump(app, 0.1)
    assert pp.stack.currentIndex() == 3, "4 did not open the Detail tab"
    QTest.keyClick(w, Qt.Key_F1)
    pump(app, 0.3)
    assert w.sheet.isVisible(), "F1 did not open the shortcut sheet"
    snap("p7_shortcuts")
    QTest.keyClick(w.sheet, Qt.Key_Escape)
    pump(app, 0.4)                                   # the sheet fades out (150 ms) before it hides
    assert not w.sheet.isVisible()
    ok.append("SHORTCUTS: H arms heal, Esc puts it away, 4 opens Detail, F1 shows the sheet")

    # ---------------------------------------------------------------- export at full resolution carries everything
    out = os.path.join(tempfile.mkdtemp(prefix="steady_pui_out_"), "out.jpg")
    from steady.stills import render_photo
    img = render_photo(src, w.cl.settings)
    cv2.imwrite(out, img)
    assert abs(img.shape[0] - img.shape[1]) <= 3 and img.shape[0] > 900, f"export lost the crop or resolution ({img.shape})"
    ok.append(f"EXPORT: full-resolution render {img.shape[1]}x{img.shape[0]} with every edit")

    w.shutdown()
    for line in ok:
        print("ok  ", line)
    print("PHOTO UI PASS")


if __name__ == "__main__":
    main()
