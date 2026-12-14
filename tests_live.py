"""The real window: looks, colour sliders and effects reach the preview (video and photo), edits made while Steady
is busy are applied afterwards, the inspector shows one page at a time, and the window never freezes.

  python tests_live.py      -> LIVE PASS"""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
R = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, R)
sys.path.insert(0, os.path.join(R, "tools"))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtCore import QPoint, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from ui_shots import boot, pump, wait_idle  # noqa: E402

VIDEO = os.path.join(R, "assets", "samples", "sample_video.mp4")
PHOTO = os.path.join(R, "assets", "samples", "sample_photo.jpg")


def main():
    from steady import looks
    from steady.grade import Grade, apply_grade
    from steady.lookbrowser import LookTile
    ok = []
    # ------------------------------------------------------------ the LUT grade matches the exact maths
    img = cv2.resize(cv2.imread(PHOTO), (960, 540))
    img[:80] = np.linspace(0, 255, 960)[None, :, None].astype(np.uint8)
    worst = 0
    for n in looks.NAMES:
        g = looks.grade_for(n, 100)
        d = np.abs(apply_grade(img, g).astype(np.int16) - apply_grade(img, g, exact=True))
        worst = max(worst, int(d.max()))
        assert d.mean() < 1.0, n
    assert worst <= 5, worst
    g = Grade(exposure=20, saturation=30, curve=40)
    apply_grade(img, g)
    t = time.perf_counter()
    for _ in range(5):
        apply_grade(img, g)
    ms = (time.perf_counter() - t) / 5 * 1000
    ok.append(f"GRADE LUT: within {worst} levels of the exact maths, {ms:.0f} ms per 960 px frame")

    app, w = boot()
    w.resize(1600, 1000)
    w.show()
    gaps, last = [], [time.perf_counter()]

    def tick():
        now = time.perf_counter()
        gaps.append(now - last[0])
        last[0] = now
    tm = QTimer()
    tm.setInterval(5)
    tm.timeout.connect(tick)

    def frame():
        pump(app, 0.7)
        wait_idle(app, w)
        pump(app, 0.7)
        im = w.pv.pb.toImage().convertToFormat(QImage.Format_RGB888)
        a = np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine())[:, :im.width() * 3]
        return a.reshape(im.height(), im.width(), 3).astype(np.float32)

    # ------------------------------------------------------------ video: one page, looks and sliders reach the preview
    w.new_project(VIDEO)
    wait_idle(app, w)
    w.tl.setValue(40)
    pump(app, 1.0)
    vis = [a.title for a in w.accs if a.isVisible()]
    assert vis == ["Looks & colour"], vis
    w.rail_picked("stabilize")
    pump(app, 0.5)
    vis = [a.title for a in w.accs if a.isVisible()]
    assert vis[0] == "Stabilize" and "Looks & colour" not in vis, vis
    w.rail_picked("colour")
    pump(app, 1.5)
    ok.append("PAGES: the inspector shows one section, picked on the rail")
    a0 = frame()
    tile = [t for t in w.g_looks.findChildren(LookTile) if t.isVisible() and t.name][2]
    QTest.mouseClick(tile, Qt.LeftButton, Qt.NoModifier, tile.rect().center())
    a1 = frame()
    assert np.abs(a1 - a0).mean() > 2 and w.cl.settings.get("lk") == tile.name, "a clicked look did not reach the preview"
    sl = w.g_sliders["contrast"]
    y = sl.height() // 2
    QTest.mousePress(sl, Qt.LeftButton, Qt.NoModifier, QPoint(sl.width() // 2, y))
    for x in range(sl.width() // 2, sl.width() - 4, 8):
        QTest.mouseMove(sl, QPoint(x, y))
        pump(app, 0.02)
    QTest.mouseRelease(sl, Qt.LeftButton, Qt.NoModifier, QPoint(sl.width() - 5, y))
    a2 = frame()
    assert np.abs(a2 - a1).mean() > 2, "a dragged colour slider did not reach the preview"
    w.rail_picked("fx")
    pump(app, 0.5)
    w.fx_panel.add("vhs")          # effects are layers added from tiles now (fx_browser.py)
    a3 = frame()
    assert np.abs(a3 - a2).mean() > 1, "an effect did not reach the preview"
    ok.append("VIDEO: a clicked look, a dragged slider and an effect all change the preview")
    # an edit while Steady is busy is applied when the job ends
    w.busy = "test"
    g = w._cur_grade()[0]
    g.saturation = -100
    w._store_grade(g, w._cur_grade()[1])
    w.touch()
    pump(app, 0.5)
    w.busy = None
    w._then = None
    w.finish("test", None)
    a4 = frame()
    sat = cv2.cvtColor(a4.astype(np.uint8), cv2.COLOR_RGB2HSV)[..., 1].mean()
    assert sat < 8, f"an edit made while busy was lost (saturation {sat:.0f})"
    ok.append("BUSY: an edit made during a job is applied when the job ends")
    # playback with a heavy look stays responsive
    w.g_looks.picked.emit("Portrait 400", 100.0)
    pump(app, 0.5)
    w.tl.setValue(0)
    gaps.clear()
    last[0] = time.perf_counter()
    tm.start()
    w.toggle_play()
    pump(app, 2.5)
    w.stop_play()
    pump(app, 0.5)
    tm.stop()
    worst_gap = max(gaps) * 1000
    assert worst_gap < 400, f"the window froze for {worst_gap:.0f} ms"
    ok.append(f"RESPONSIVE: longest window freeze {worst_gap:.0f} ms while playing a heavy look")
    # ------------------------------------------------------------ photo: the rail opens LOOKS / EFFECTS, looks apply
    w.new_project(PHOTO)
    wait_idle(app, w)
    pump(app, 1.5)
    from steady.photo_panel import TABS
    w.rail_picked("fx")
    pump(app, 0.3)
    assert w.photo_p.tabs.index() == TABS.index("FX"), "EFFECTS on the rail did not open the photo effects"
    w.rail_picked("colour")
    pump(app, 0.3)
    assert w.photo_p.tabs.index() == TABS.index("LOOKS")
    b0 = frame()
    w.photo_p.looks.picked.emit("Noir", 100.0)
    b1 = frame()
    if b1.shape != b0.shape:
        b1 = cv2.resize(b1, (b0.shape[1], b0.shape[0]))
    assert np.abs(b1 - b0).mean() > 5, "a photo look did not reach the preview"
    ok.append("PHOTO: the rail opens LOOKS and EFFECTS, and a look changes the photo")
    w.shutdown()
    for line in ok:
        print("ok  ", line)
    print("LIVE PASS")


if __name__ == "__main__":
    main()
