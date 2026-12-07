"""Screenshots for the download page (site/*.webp), from the real app, offscreen.

  QT_QPA_PLATFORM=offscreen python tools/site_shots.py"""
import json
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import cv2  # noqa: E402
from PySide6.QtCore import QRectF, Qt  # noqa: E402
from PySide6.QtGui import QImage, QPainter  # noqa: E402

from ui_shots import boot, pump, wait_idle  # noqa: E402

SITE = os.path.join(ROOT, "site")


def save(img, name, w=1200):
    img = img.scaledToWidth(w, Qt.SmoothTransformation)
    tmp = os.path.join(SITE, name + ".png")
    img.save(tmp)
    from PIL import Image
    Image.open(tmp).convert("RGB").save(os.path.join(SITE, name + ".webp"), "WEBP", quality=82, method=6)
    os.remove(tmp)
    print("wrote", name)


def captions_shot():
    """Two real frames with animated captions mid-word: English (Pop) and Arabic (Box)."""
    from steady.captions_fx import attach_words
    from steady.project import TextItem
    from steady.titles import PRESETS, apply_style, draw_text_item
    style = [p for p in PRESETS if p[0] == "caption"][0][2]
    cap = cv2.VideoCapture(os.path.join(ROOT, "assets", "samples", "sample_video.mp4"))
    frames = []
    for pos in (40, 120):
        cap.set(cv2.CAP_PROP_POS_FRAMES, pos)
        frames.append(cv2.cvtColor(cap.read()[1], cv2.COLOR_BGR2RGB))
    out = QImage(1200, 675, QImage.Format_RGB32)
    p = QPainter(out)
    for k, (txt, fam, ws, st, tm) in enumerate([
            ("This is how your\ncaptions look", "Inter", [("This", 0, .3), ("is", .3, .5), ("how", .5, .8), ("your", .8, 1.0),
                                                         ("captions", 1.0, 1.6), ("look", 1.6, 2.0)], "pop", 1.1),
            ("هكذا تظهر الترجمة\nفي فيديوهاتك", "Ibm Plex Sans Arabic", [("هكذا", 0, .4), ("تظهر", .4, .8), ("الترجمة", .8, 1.4),
                                                                           ("في", 1.4, 1.6), ("فيديوهاتك", 1.6, 2.4)], "box", 1.0)]):
        f = frames[k]
        img = QImage(f.data, f.shape[1], f.shape[0], f.strides[0], QImage.Format_RGB888).copy()
        r = QRectF(k * 600, 0, 600, 675)
        p.drawImage(r, img, QRectF(img.width() / 2 - img.height() * 600 / 675 / 2, 0, img.height() * 600 / 675, img.height()))
        it = TextItem(text=txt, start=0, dur=2.6, y=0.72)
        apply_style(it, dict(style))
        it.family, it.size = fam, 0.085
        it.words, it.kstyle = attach_words(txt, ws, 0), st
        draw_text_item(p, it, r, tm)
    p.end()
    save(out, "steady-captions")


def main():
    app, w = boot((1440, 900), mode="max")
    pump(app, 0.5)
    w.new_project(os.path.join(ROOT, "assets", "samples", "sample_video.mp4"))
    wait_idle(app, w)
    pump(app, 0.6)
    from steady.templates_sheet import TemplatesSheet
    sh = TemplatesSheet(w)
    sh.resize(1000, 750)
    sh.show()
    sh._pick(0)
    pump(app, 0.8)
    save(sh.grab().toImage(), "steady-templates")
    sh.close()
    w.store.set("brand", json.dumps(dict(logo=os.path.join(ROOT, "assets", "steady.png"), corner="br", size=14, opacity=90,
                                         intro="", outro="", colors=["#ffffff", "#3fcb82", "#121316"], font="")))
    w.store.set("client_name", "Al Noor Co.")
    from steady.business_sheet import BusinessSheet
    bs = BusinessSheet(w, 0)
    bs.resize(1000, 750)
    bs.show()
    pump(app, 0.8)
    save(bs.grab().toImage(), "steady-max")
    bs.close()
    captions_shot()
    w.store.set("brand", "")
    w.shutdown()


if __name__ == "__main__":
    main()
