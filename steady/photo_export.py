"""SAVE PHOTO dialog: format, quality, size, output sharpening, watermark - and batch to every photo."""
import json
import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QVBoxLayout)

from . import theme as T
from .widgets import Segmented, TickSlider, Toggle

FORMATS = [("JPEG", ".jpg"), ("PNG", ".png"), ("WebP", ".webp"), ("TIFF", ".tif")]
SIZES = [("Original size", 0), ("4000 px long edge", 4000), ("2048 px (web)", 2048), ("1080 px (social)", 1080), ("Custom", -1)]


class PhotoExportDialog(QDialog):
    def __init__(self, parent, src, n_photos=1, store=None):
        super().__init__(parent)
        from .widgets import pop_in as _pop
        _pop(self)
        self.setWindowTitle("Save photo")
        self.setModal(True)
        self.setMinimumWidth(440)
        self.store = store
        self.src = src
        v = QVBoxLayout(self)
        v.setSpacing(12)
        title = QLabel("SAVE PHOTO")
        title.setFont(T.mono(12, True, 3))
        v.addWidget(title)

        g = QGridLayout()
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(8)

        def lab(t):
            w = QLabel(t)
            w.setObjectName("muted")
            w.setFont(T.mono(9, True, 1.3))
            return w

        self.fmt = Segmented([f[0] for f in FORMATS])
        self.fmt.changed.connect(self._fmt)
        g.addWidget(lab("FORMAT"), 0, 0)
        g.addWidget(self.fmt, 0, 1)

        self.quality = TickSlider(50, 100, 92, ticks=0, height=22)
        self.q_val = QLabel("92")
        self.q_val.setFont(T.mono(10, True))
        self.quality.valueChanged.connect(lambda x: self.q_val.setText(str(int(x))))
        qrow = QHBoxLayout()
        qrow.addWidget(self.quality, 1)
        qrow.addWidget(self.q_val)
        g.addWidget(lab("QUALITY"), 1, 0)
        g.addLayout(qrow, 1, 1)

        self.size = QComboBox()
        self.size.addItems([s[0] for s in SIZES])
        self.size.currentIndexChanged.connect(self._size)
        self.custom = QLineEdit()
        self.custom.setPlaceholderText("long edge in px")
        self.custom.setVisible(False)
        srow = QHBoxLayout()
        srow.addWidget(self.size, 1)
        srow.addWidget(self.custom)
        g.addWidget(lab("SIZE"), 2, 0)
        g.addLayout(srow, 2, 1)

        self.sharpen = TickSlider(0, 100, 25, ticks=0, height=22)
        self.s_val = QLabel("25")
        self.s_val.setFont(T.mono(10, True))
        self.sharpen.valueChanged.connect(lambda x: self.s_val.setText(str(int(x))))
        shrow = QHBoxLayout()
        shrow.addWidget(self.sharpen, 1)
        shrow.addWidget(self.s_val)
        g.addWidget(lab("OUTPUT SHARPEN"), 3, 0)
        g.addLayout(shrow, 3, 1)

        self.watermark = QLineEdit()
        self.watermark.setPlaceholderText("optional - e.g. © your name")
        g.addWidget(lab("WATERMARK"), 4, 0)
        g.addWidget(self.watermark, 4, 1)

        self.all = Toggle(False)
        self.all_lab = lab(f"ALL {n_photos} PHOTOS")
        arow = QHBoxLayout()
        arow.addWidget(self.all)
        arow.addWidget(self.all_lab)
        arow.addStretch()
        g.addWidget(lab("BATCH"), 5, 0)
        g.addLayout(arow, 5, 1)
        self.all.setEnabled(n_photos > 1)
        v.addLayout(g)

        brow = QHBoxLayout()
        b_cancel = QPushButton("CANCEL")
        b_cancel.clicked.connect(self.reject)
        b_save = QPushButton("SAVE")
        b_save.setObjectName("primary")
        b_save.clicked.connect(self._save)
        brow.addStretch()
        brow.addWidget(b_cancel)
        brow.addWidget(b_save)
        v.addLayout(brow)
        self.out = None
        if store:
            try:
                last = json.loads(store.get("photo_export") or "{}")
            except ValueError:
                last = {}
            if last:
                self.fmt.setIndex(int(last.get("fmt", 0)))
                self.quality.setValue(int(last.get("quality", 92)), emit=True)
                self.size.setCurrentIndex(int(last.get("size", 0)))
                self.sharpen.setValue(int(last.get("sharpen", 25)), emit=True)
                self.watermark.setText(last.get("watermark", ""))
        self._fmt(self.fmt.index())

    def _fmt(self, i):
        self.quality.setEnabled(FORMATS[i][1] in (".jpg", ".webp"))

    def _size(self, i):
        self.custom.setVisible(SIZES[i][1] == -1)

    def options(self):
        i = self.size.currentIndex()
        long_edge = SIZES[i][1]
        if long_edge == -1:
            try:
                long_edge = int(self.custom.text())
            except ValueError:
                long_edge = 0
        return dict(long_edge=long_edge, sharpen=self.sharpen.value(), watermark=self.watermark.text(),
                    quality=int(self.quality.value()), ext=FORMATS[self.fmt.index()][1], all=self.all.isChecked())

    def _save(self):
        o = self.options()
        if self.store is not None:
            self.store.set("photo_export", json.dumps(dict(fmt=self.fmt.index(), quality=o["quality"], size=self.size.currentIndex(),
                                                           sharpen=o["sharpen"], watermark=o["watermark"])))
        folder = (self.store.get("out_dir") if self.store else "") or os.path.dirname(self.src)
        stem = os.path.splitext(os.path.basename(self.src))[0]
        if o["all"]:
            d = QFileDialog.getExistingDirectory(self, "Save all photos into", folder)
            if not d:
                return
            self.out = d
        else:
            default = os.path.join(folder, f"{stem}_steady{o['ext']}")
            out, _ = QFileDialog.getSaveFileName(self, "Save photo", default, f"{FORMATS[self.fmt.index()][0]} (*{o['ext']})")
            if not out:
                return
            if not out.lower().endswith(o["ext"]):
                out += o["ext"]
            self.out = out
        self.accept()
