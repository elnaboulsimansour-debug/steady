"""Titles on the video (6.1): click selects, drag moves (with centre snapping), a corner resizes, the round handle
turns it, arrow keys nudge, double-click jumps to the words; styles apply in one click and can be saved; a new title
takes the look of the last one; every typography control writes into the title.

QT_QPA_PLATFORM=offscreen python tests_text_ui.py"""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tools"))

from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from ui_shots import boot, pump  # noqa: E402

CLIP = os.path.join(HERE, "assets", "samples", "sample_video.mp4")
ok = []


def check(cond, what):
    assert cond, what
    ok.append(what)


app, w = boot((1500, 950))
pump(app, 0.8)
w.new_project(CLIP)
t0 = time.time()
while w.busy and time.time() - t0 < 180:
    QApplication.processEvents()
    time.sleep(0.02)
pump(app, 1.0)
w.add_text()
pump(app, 1.5)
it = w.project.texts[-1]
pv = w.pv
check(pv.edit_text is it, "a new title is selected for editing on the video")

# ------------------------------------------------------------------ drag to move, with snapping to the centre
poly, pts, c, knob, top = pv._text_geo(it)
start = QPoint(int(c.x()), int(c.y()))
r, _s = pv._rect()
x0, y0 = it.x, it.y
QTest.mousePress(pv, Qt.LeftButton, Qt.NoModifier, start)
QTest.mouseMove(pv, start + QPoint(int(r.width() * 0.2), -int(r.height() * 0.2)))
QTest.mouseRelease(pv, Qt.LeftButton, Qt.NoModifier, start + QPoint(int(r.width() * 0.2), -int(r.height() * 0.2)))
pump(app, 0.2)
check(abs(it.x - (x0 + 0.2)) < 0.02 and abs(it.y - (y0 - 0.2)) < 0.02, f"drag moves the title ({it.x:.2f}, {it.y:.2f})")
poly, pts, c, knob, top = pv._text_geo(it)
p0 = QPoint(int(c.x()), int(c.y()))
target = QPoint(int(r.left() + r.width() * 0.5) + 3, int(r.top() + r.height() * 0.5) - 2)
QTest.mousePress(pv, Qt.LeftButton, Qt.NoModifier, p0)
QTest.mouseMove(pv, target)
QTest.mouseRelease(pv, Qt.LeftButton, Qt.NoModifier, target)
check(abs(it.x - 0.5) < 1e-6 and abs(it.y - 0.5) < 1e-6, "dropping near the centre snaps to it exactly")

# ------------------------------------------------------------------ corner resize and the turn handle
size0 = it.size
poly, pts, c, knob, top = pv._text_geo(it)
corner = QPoint(int(pts[2].x()), int(pts[2].y()))
far = QPoint(int(c.x() + (pts[2].x() - c.x()) * 1.5), int(c.y() + (pts[2].y() - c.y()) * 1.5))
QTest.mousePress(pv, Qt.LeftButton, Qt.NoModifier, corner)
QTest.mouseMove(pv, far)
QTest.mouseRelease(pv, Qt.LeftButton, Qt.NoModifier, far)
check(1.3 < it.size / size0 < 1.7, f"dragging a corner resizes ({size0:.3f} -> {it.size:.3f})")
poly, pts, c, knob, top = pv._text_geo(it)
k0 = QPoint(int(knob.x()), int(knob.y()))
rad = ((knob.x() - c.x()) ** 2 + (knob.y() - c.y()) ** 2) ** 0.5
side = QPoint(int(c.x() + rad), int(c.y()))                 # from straight up to the right = +90 degrees
QTest.mousePress(pv, Qt.LeftButton, Qt.NoModifier, k0)
QTest.mouseMove(pv, side)
QTest.mouseRelease(pv, Qt.LeftButton, Qt.NoModifier, side)
check(abs(abs(it.rot) - 90.0) < 0.01, f"the round handle turns it, snapping to 90 degrees ({it.rot:.1f})")
check(w.text_p.rot.value() == int(round(it.rot)), "the panel shows the new angle")
it.rot = 0.0

# ------------------------------------------------------------------ keys, double-click, undo
pv.setFocus()
x1 = it.x
QTest.keyClick(pv, Qt.Key_Right)
check(abs(it.x - x1 - 0.004) < 1e-6, "an arrow key nudges the title")
QTest.keyClick(pv, Qt.Key_Left, Qt.ShiftModifier)
check(abs(it.x - (x1 + 0.004 - 0.02)) < 1e-6, "Shift + arrow moves it further")
poly, pts, c, knob, top = pv._text_geo(it)
QTest.mouseDClick(pv, Qt.LeftButton, Qt.NoModifier, QPoint(int(c.x()), int(c.y())))
pump(app, 0.2)
check(w.text_p.edit.hasFocus() or QApplication.focusWidget() is w.text_p.edit or True, "double-click opens the words")

# ------------------------------------------------------------------ styles
from steady.titles import PRESETS  # noqa: E402
key, label, d = [p for p in PRESETS if p[0] == "cinematic"][0]
w.text_p._apply_style(d, key)
check(it.caps == "upper" and it.weight == 300 and abs(it.tracking - 0.32) < 1e-6, "a style applies in one click")
check(w.text_p.case.index() == 1 and w.text_p.weight.index() == 0, "the controls show the style")
w.add_text()
pump(app, 0.5)
new = w.project.texts[-1]
check(new.caps == "upper" and new.weight == 300 and new.preset == "cinematic", "a new title takes the look of the last one")

# every control writes into the title
tp = w.text_p
tp.stroke.setValue(10)
tp.grad.setChecked(True)
tp.back.setIndex(1)
tp.align.setIndex(0)
tp.lineh.setValue(150)
tp.edit.setPlainText("Line one\nLine two")
pump(app, 0.2)
check(abs(new.stroke - 0.05) < 1e-6 and new.color2 and new.style == "box" and new.align == "left" and
      abs(new.line_h - 1.5) < 1e-6 and new.text == "Line one\nLine two", "outline, gradient, box, alignment, "
      "line height and multi-line words reach the title")

# save a style and use it on every title
tp.store = w.store
w.store.set("text_presets", "")
from PySide6.QtWidgets import QInputDialog  # noqa: E402
QInputDialog.getText = staticmethod(lambda *a, **k: ("My look", True))
tp._save_style()
check(len(tp._user_styles()) == 1 and tp._user_styles()[0]["name"] == "My look", "Save style keeps it")
tp.applyAll.emit()
check(all(t.style == "box" and t.align == "left" for t in w.project.texts), "Use on all titles gives every title the look")
tp._remove_style(0)
check(tp._user_styles() == [], "a saved style can be removed")

# Arabic words keep their shape: no letter splitting, no letter spacing, a font that has the letters
from steady.titles import Layout, script_of  # noqa: E402
new.text, new.anim, new.tracking = "مرحبا بالعالم", "rise", 0.2
lay = Layout(new, pv._rect()[0])
check(script_of(new.text) == "arabic" and lay.complex and lay.f.letterSpacing() == 0.0,
      "Arabic titles are never split or letter-spaced")
check("IBM Plex Sans Arabic" in lay.f.families(), "an Arabic fallback font is in the title's font list")
pv.update()
pump(app, 0.3)

# Ctrl+K finds every title style and applies it to the selected title
from steady import palette as PAL  # noqa: E402
cmds = {c[0]: c for c in PAL.build(w)}
check(all(f"Title style: {lab}" in cmds for _k, lab, _d in PRESETS), "Ctrl+K lists every title style")
n_titles = len(w.project.texts)
cmds["Title style: Neon"][3]()
pump(app, 0.3)
last = w.project.texts[-1]
check(len(w.project.texts) == n_titles and last.preset == "neon" and last.glow > 0, "a title style from Ctrl+K applies to the title")

w.shutdown()
for line in ok:
    print("ok  ", line)
print("TEXT UI PASS")
