"""Every keyboard shortcut in one table - registered on the window AND shown in the shortcut sheet (? or F1),
so the two can never disagree."""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import QWidget

from . import i18n
from . import theme as T

# (group, keys shown, description, Qt key sequence(s) to bind or None if handled elsewhere, action name)
TABLE = [
    ("General", "Ctrl+K", "Search everything: tools, looks, effects, settings", ["Ctrl+K"], "open_palette"),
    ("General", "Ctrl+Z", "Undo", ["Ctrl+Z"], "undo_any"),
    ("General", "Ctrl+Y  /  Ctrl+Shift+Z", "Redo", ["Ctrl+Y", "Ctrl+Shift+Z"], "redo_any"),
    ("General", "Ctrl+O", "Open a video or photo", None, None),
    ("General", "Ctrl+S", "Save the project", None, None),
    ("General", "Ctrl+E", "Export the video  /  save the photo", ["Ctrl+E"], "export_any"),
    ("General", "Ctrl+,", "Settings", ["Ctrl+,"], "open_settings"),
    ("General", "?  or  F1", "This sheet", ["F1", "?"], "show_shortcuts"),
    ("General", "Esc", "Put the current tool away", ["Esc"], "escape_tool"),
    ("View", "\\", "Hold to see the original", None, None),
    ("View", "Ctrl+B", "Show / hide the media bin", ["Ctrl+B"], "toggle_bin"),
    ("View", "Ctrl+0", "Fit to the window", ["Ctrl+0"], "zoom_fit"),
    ("View", "Ctrl+1  /  double-click", "100%  (actual pixels)", ["Ctrl+1"], "zoom_actual"),
    ("View", "Ctrl++  /  Ctrl+-  /  wheel", "Zoom in / out", ["Ctrl++", "Ctrl+=", "Ctrl+-"], "zoom_keys"),
    ("View", "Space + drag  /  middle drag", "Move around a zoomed picture", None, None),
    ("Video", "Space", "Play / pause", None, None),
    ("Video", "Left / Right  (Shift: x10)", "Step one frame", None, None),
    ("Video", "S", "Split the clip at the playhead", None, None),
    ("Photo", "1 ... 9", "Develop tabs: Looks, Light, Colour, Detail, Effects, Masks, Retouch, Geometry, History", None, None),
    ("Photo", "O", "Select an object by clicking it (mask)", ["O"], "tool_select"),
    ("Photo", "X", "Remove an object by clicking it", ["X"], "tool_remove"),
    ("Photo", "H", "Heal brush", ["H"], "tool_heal"),
    ("Photo", "[  /  ]", "Smaller / bigger heal brush", ["[", "]"], "brush_keys"),
    ("Photo", "B", "Mask brush", ["B"], "tool_brush"),
    ("Photo", "M", "Show / hide the selected mask", ["M"], "toggle_mask"),
    ("Photo", "W", "White-balance picker", ["W"], "tool_wb"),
    ("Photo", "C", "Crop", ["C"], "tool_crop"),
    ("Photo", "Alt + click", "Take a part away from a selection", None, None),
]


def install(win):
    """Bind every shortcut in TABLE to the window method of the same name."""
    win._shortcuts = []
    for _g, _k, _d, seqs, action in TABLE:
        if not seqs or not action:
            continue
        fn = getattr(win, action, None)
        if fn is None:
            continue
        for sq in seqs:
            sc = QShortcut(QKeySequence(sq), win)
            sc.setContext(Qt.WindowShortcut)
            if action in ("zoom_keys", "brush_keys"):
                sc.activated.connect(lambda sq=sq, fn=fn: fn(sq))
            else:
                sc.activated.connect(fn)
            win._shortcuts.append(sc)


class ShortcutSheet(QWidget):
    """A dimmed overlay with every shortcut, grouped. Esc, a click or ? closes it."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, False)
        self.setFocusPolicy(Qt.StrongFocus)
        self.hide()
        self._k = 1.0                          # fade/scale-in progress, painted directly (no graphics effect)
        from PySide6.QtCore import QTimer
        self._tm = QTimer(self)
        self._tm.setInterval(16)
        self._tm.timeout.connect(self._step)

    def _step(self):
        if getattr(self, "_closing", False):                 # fading out, then gone
            self._k = max(0.0, self._k - 16 / 150)
            if self._k <= 0.0:
                self._tm.stop()
                self._closing = False
                self.hide()
            self.update()
            return
        self._k = min(1.0, self._k + 16 / 220)
        if self._k >= 1.0:
            self._tm.stop()
        self.update()

    def open(self):
        self.setGeometry(self.parent().rect())
        self.raise_()
        self.show()
        self.setFocus()
        self._closing = False
        self._k = 0.0 if T.motion() else 1.0
        self._tm.start()

    def close_sheet(self):
        if T.motion() and self.isVisible() and self._k > 0.05:
            self._closing = True
            self._tm.start()
            return
        self.hide()

    def keyPressEvent(self, e):
        self.close_sheet()

    def mousePressEvent(self, e):
        self.close_sheet()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        e_ = 1 - (1 - self._k) ** 3
        p.fillRect(self.rect(), QColor(0, 0, 0, int(200 * e_)))
        p.setOpacity(e_)
        p.translate(0, (1 - e_) * 18)                    # the card rises into place
        groups = []
        for g, k, d, *_ in TABLE:
            if not groups or groups[-1][0] != g:
                groups.append((g, []))
            groups[-1][1].append((k, d))
        cw = min(1080, self.width() - 80)
        col_w = (cw - 60) / 2
        rows_h = 26
        # two columns: General + View | Video + Photo
        cols = [groups[:2], groups[2:]]
        heights = [sum(44 + len(items) * rows_h for _g, items in c) for c in cols]
        ch = max(heights) + 110
        x0, y0 = (self.width() - cw) / 2, max(30, (self.height() - ch) / 2)
        p.setPen(QPen(QColor(T.LINE2), 1))
        p.setBrush(QColor(T.PANEL))
        p.drawRoundedRect(QRectF(x0, y0, cw, ch), 18, 18)
        p.setPen(QColor(T.TEXT))
        p.setFont(T.ui_font(20, True))
        p.drawText(QRectF(x0 + 30, y0 + 22, cw - 60, 34), Qt.AlignLeft | Qt.AlignVCenter, i18n.t("Keyboard shortcuts"))
        p.setPen(QColor(T.FAINT))
        p.setFont(T.mono(9, False, 1))
        p.drawText(QRectF(x0 + 30, y0 + 22, cw - 60, 34), Qt.AlignRight | Qt.AlignVCenter, i18n.t("ANY KEY CLOSES"))
        for ci, col in enumerate(cols):
            x = x0 + 30 + ci * (col_w + 0)
            y = y0 + 80
            for g, items in col:
                p.setPen(QColor(T.GREEN))
                p.setFont(T.mono(10, True, 2))
                p.drawText(QRectF(x, y, col_w, 22), Qt.AlignLeft | Qt.AlignVCenter, i18n.t(g))
                y += 30
                for k, d in items:
                    p.setPen(Qt.NoPen)
                    p.setFont(T.mono(10, True, 0.5))
                    kw = min(col_w * 0.46, p.fontMetrics().horizontalAdvance(k) + 18)
                    p.setBrush(QColor(T.PANEL2))
                    p.drawRoundedRect(QRectF(x, y + 2, kw, 21), 6, 6)
                    p.setPen(QColor(T.TEXT))
                    p.drawText(QRectF(x, y + 2, kw, 21), Qt.AlignCenter, k)
                    p.setPen(QColor(T.MUTED))
                    p.setFont(T.ui_font(10))
                    p.drawText(QRectF(x + kw + 12, y, col_w - kw - 24, rows_h), Qt.AlignLeft | Qt.AlignVCenter,
                               p.fontMetrics().elidedText(i18n.t(d), Qt.ElideRight, int(col_w - kw - 24)))
                    y += rows_h
                y += 14
