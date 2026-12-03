"""Font picker: a button that opens a searchable, categorised list where every font is shown writing *your* text.

Hovering a font previews it live on the canvas (hovered(family)); moving away restores the original
(hovered("")); a click picks it. If the text is Arabic, Hindi or Russian only fonts that can write it are listed.
Keyboard: type to search, Up/Down to move (and preview), Enter to pick, Esc to cancel.
"""
from PySide6.QtCore import QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget

from . import fonts
from . import i18n
from . import theme as T


class _List(QWidget):
    hovered = Signal(str)
    picked = Signal(str)
    ROW = 54

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.items, self.sample, self.current, self.hot = [], "Aa", "", -1

    def set_items(self, items, sample, current):
        self.items, self.sample, self.current = items, sample, current
        self.hot = next((i for i, d in enumerate(items) if d["family"] == current), -1)
        self.setFixedHeight(max(1, len(items)) * self.ROW)
        self.update()

    def sizeHint(self):
        return QSize(360, max(1, len(self.items)) * self.ROW)

    def _at(self, y):
        i = int(y // self.ROW)
        return i if 0 <= i < len(self.items) else -1

    def mouseMoveEvent(self, e):
        i = self._at(e.position().y())
        if i != self.hot:
            self.hot = i
            self.update()
            if i >= 0:
                self.hovered.emit(self.items[i]["family"])

    def leaveEvent(self, e):
        self.hovered.emit("")

    def mouseReleaseEvent(self, e):
        i = self._at(e.position().y())
        if i >= 0:
            self.picked.emit(self.items[i]["family"])

    def move_hot(self, step):
        if not self.items:
            return
        self.hot = max(0, min(len(self.items) - 1, (self.hot if self.hot >= 0 else -1) + step))
        self.update()
        self.hovered.emit(self.items[self.hot]["family"])
        return self.hot * self.ROW

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        top, bot = e.rect().top(), e.rect().bottom()
        for i, d in enumerate(self.items):
            y = i * self.ROW
            if y + self.ROW < top or y > bot:
                continue
            r = QRectF(0, y, self.width(), self.ROW)
            if i == self.hot:
                p.fillRect(r, QColor(T.PANEL2))
            if d["family"] == self.current:
                p.fillRect(QRectF(0, y + 10, 3, self.ROW - 20), QColor(T.GREEN))
            p.setPen(QColor(T.FAINT))
            p.setFont(T.mono(9, True, 1))
            label = f'{d["family"]}  ·  {i18n.t(d["category"])}'
            (i18n.draw_raw or QPainter.drawText)(p, r.adjusted(14, 6, -10, 0), Qt.AlignLeft | Qt.AlignTop, label)
            f = QFont(d["family"])
            f.setPixelSize(24)
            f.setBold(d.get("weight", 400) >= 600)
            p.setFont(f)
            p.setPen(QColor(T.TEXT))
            s = QFontMetrics(f).elidedText(self.sample, Qt.ElideRight, int(r.width() - 28))
            (i18n.draw_raw or QPainter.drawText)(p, r.adjusted(14, 18, -10, -2), Qt.AlignLeft | Qt.AlignVCenter, s)


class FontPopup(QFrame):
    hovered = Signal(str)
    picked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.setObjectName("fontPopup")
        self.setStyleSheet(f"QFrame#fontPopup {{ background:{T.PANEL}; border:1px solid {T.LINE}; border-radius:8px; }}")
        self.resize(400, 520)
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText(i18n.t("Search fonts..."))
        v.addWidget(self.search)
        chips = QHBoxLayout()
        chips.setSpacing(4)
        self.cat_btns = []
        for c in fonts.CATEGORIES:
            b = QPushButton(i18n.t("Hindi") if c == "Devanagari" else i18n.t(c))
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet("padding: 3px 7px; font-size: 10px;")
            b.clicked.connect(lambda _=False, cc=c: self.set_cat(cc))
            chips.addWidget(b)
            self.cat_btns.append((c, b))
        v.addLayout(chips)
        self.list = _List()
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setWidget(self.list)
        self.scroll = sc
        v.addWidget(sc, 1)
        self.cat, self.sample, self.current = "All", "Aa", ""
        self.search.textChanged.connect(self._fill)
        self.list.hovered.connect(self.hovered.emit)
        self.list.picked.connect(self._pick)
        self.search.installEventFilter(self)

    def eventFilter(self, o, e):
        from PySide6.QtCore import QEvent
        if o is self.search and e.type() == QEvent.KeyPress:
            k = e.key()
            if k in (Qt.Key_Down, Qt.Key_Up):
                y = self.list.move_hot(1 if k == Qt.Key_Down else -1)
                if y is not None:
                    self.scroll.ensureVisible(0, y + _List.ROW // 2, 0, _List.ROW)
                return True
            if k in (Qt.Key_Return, Qt.Key_Enter) and self.list.hot >= 0:
                self._pick(self.list.items[self.list.hot]["family"])
                return True
            if k == Qt.Key_Escape:
                self.hovered.emit("")
                self.close()
                return True
        return super().eventFilter(o, e)

    def set_cat(self, c):
        self.cat = c
        self._fill()

    def open_for(self, anchor, sample, current):
        self.sample = (sample or "").strip()[:28] or "Aa Bb Cc 123"
        self.current = current
        self.search.clear()
        self._fill()
        pos = anchor.mapToGlobal(QPoint(0, anchor.height() + 4))
        self.move(pos)
        self.show()
        self.search.setFocus()
        if self.list.hot >= 0:
            self.scroll.ensureVisible(0, self.list.hot * _List.ROW, 0, _List.ROW * 3)

    def _fill(self):
        script = fonts.script_of(self.sample)
        q = self.search.text().strip().lower()
        items = [d for d in fonts.entries(self.cat, script) if not q or q in d["family"].lower() or q in d["category"].lower()]
        for c, b in self.cat_btns:
            b.setChecked(c == self.cat)
        self.list.set_items(items, self.sample, self.current)

    def _pick(self, fam):
        self.picked.emit(fam)
        self.close()

    def closeEvent(self, e):
        self.hovered.emit("")
        super().closeEvent(e)


class FontPicker(QPushButton):
    """Shows the current font in itself; opens the popup."""
    picked = Signal(str)
    hovered = Signal(str)

    def __init__(self):
        super().__init__()
        self.family, self.sample = T.FAMILY, ""
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(40)
        self.popup = None
        self.clicked.connect(self._open)

    def set_family(self, fam, sample=""):
        self.family, self.sample = fam, sample
        self.setText(fam)
        f = QFont(fam)
        f.setPixelSize(17)
        self.setFont(f)
        self.setStyleSheet(f"font-family:'{fam}'; font-size:17px; text-align:left; padding: 4px 12px; letter-spacing:0px;")

    def _open(self):
        if self.popup is None:
            self.popup = FontPopup(self.window())
            self.popup.hovered.connect(self.hovered.emit)
            self.popup.picked.connect(self._picked)
        self.popup.open_for(self, self.sample, self.family)

    def _picked(self, fam):
        self.set_family(fam, self.sample)
        self.picked.emit(fam)
