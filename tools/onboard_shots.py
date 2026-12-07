"""Screenshots of the real editor in Simple, Pro and Max (Max: with the Business page open), for the first-run Workspace cards (assets/onboard).
Run after any visible change to the editor:  QT_QPA_PLATFORM=offscreen python tools/onboard_shots.py"""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from ui_shots import boot, pump  # noqa: E402

OUT = os.path.join(ROOT, "assets", "onboard")
CLIP = os.path.join(ROOT, "assets", "samples", "sample_video.mp4")


def main():
    os.makedirs(OUT, exist_ok=True)
    app, w = boot((1440, 900))
    pump(app, 0.8)
    w.new_project(CLIP)
    t0 = time.time()
    while w.busy and time.time() - t0 < 180:
        QApplication.processEvents()
        time.sleep(0.02)
    pump(app, 1.0)
    w.add_text()
    from steady.titles import PRESETS
    d = [p for p in PRESETS if p[0] == "headline"][0][2]
    w.text_p._apply_style(d, "headline")
    w.text_p.edit.setPlainText("Steady")
    w.on_text_edit()
    w.rail_picked("colour")
    w.set_mode("simple")
    pump(app, 2.0)
    for mode in ("simple", "pro", "max"):
        w.set_mode(mode)
        w.toggle_bin(mode == "pro")
        if mode == "pro":
            w.bin.add([CLIP, os.path.join(ROOT, "assets", "samples", "sample_photo.jpg")])
        w.rail_picked("colour")
        pump(app, 2.5)
        img = w.grab().toImage()
        if mode == "max":                                   # the Business page over the editor, as it opens
            from PySide6.QtGui import QColor, QPainter
            from steady.business_sheet import BusinessSheet
            sh = BusinessSheet(w)
            sh.show()
            pump(app, 1.5)
            si = sh.grab().toImage()
            sh.close()
            p = QPainter(img)
            p.fillRect(img.rect(), QColor(0, 0, 0, 120))
            p.drawImage((img.width() - si.width()) // 2, (img.height() - si.height()) // 2, si)
            p.end()
        img = img.scaled(1200, 750, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        img.save(os.path.join(OUT, mode + ".jpg"), "JPG", 88)
        print("wrote", mode)
    w.toggle_bin(False)
    w.set_mode("simple")
    w.shutdown()


if __name__ == "__main__":
    main()
