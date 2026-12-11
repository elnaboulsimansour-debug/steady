"""Simple mode is a guided path, not a smaller Pro: six steps (Open, Fix, Style, Text, Music, Export), each with one
sentence and the two or three buttons that matter. Pro and Max keep the full editor with the tool rail.

GuideCard sits at the top of the inspector. action(key) asks the main window to run something; stepChanged(i)
lets it put the right page under the card."""
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import i18n
from . import theme as T
from .icons import icon

t = i18n.t

# key, short label, heading, sentence, [(action key, icon, button text), ...]
STEPS = [
    ("open", "Open", "Your clips", "Add more videos or photos. Drag clips on the timeline to change the order.",
     [("add", "folder-open", "Add more clips"), ("bin", "layout-grid", "Show all my media")]),
    ("fix", "Fix", "Fix the problems", "Take out the shake, clean up the voice and cut the quiet gaps.",
     [("stab", "vibrate", "Stabilize"), ("voice", "mic-vocal", "Clean the voice"), ("silence", "audio-waveform", "Remove silences")]),
    ("style", "Style", "Pick a look", "One click on a look changes the colour and light of the whole clip.",
     [("looks", "palette", "Show the looks"), ("vibe", "image", "Copy a photo's look"), ("greenscreen", "square-dashed", "Green screen")]),
    ("text", "Text", "Add words", "Captions made from the speech, or a title of your own.",
     [("captions", "captions", "Auto captions"), ("title", "type", "Add a title")]),
    ("music", "Music", "Add music", "Steady's own tracks are free to use anywhere. Music gets quieter when people talk.",
     [("music", "music", "Choose music"), ("voiceover", "mic", "Record a voice-over")]),
    ("export", "Export", "Save your video", "Check it with Before / After, then pick where it is going.",
     [("compare", "eye", "Before / After"), ("export", "share", "Export")]),
]


class Stepper(QWidget):
    """Six dots joined by a line; done steps are filled, the current one is ringed. Click a step to go to it."""
    picked = Signal(int)

    def __init__(self):
        super().__init__()
        self.setFixedHeight(46)
        self.cur, self.done = 0, set()
        self.setCursor(Qt.PointingHandCursor)

    def set(self, cur, done):
        self.cur, self.done = cur, set(done)
        self.update()

    def _x(self, i):
        n = len(STEPS)
        m = 18
        return m + (self.width() - 2 * m) * i / (n - 1)

    def mousePressEvent(self, e):
        xs = [abs(e.position().x() - self._x(i)) for i in range(len(STEPS))]
        self.picked.emit(xs.index(min(xs)))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rtl = i18n.is_rtl() if hasattr(i18n, "is_rtl") else False
        n = len(STEPS)
        y = 12
        p.setPen(QPen(QColor(T.LINE2), 2))
        p.drawLine(int(self._x(0)), y, int(self._x(n - 1)), y)
        f = QFont(self.font())
        f.setPixelSize(10)
        f.setWeight(QFont.DemiBold)
        p.setFont(f)
        for k in range(n):
            i = n - 1 - k if rtl else k
            x = self._x(k)
            on = i == self.cur
            done = i in self.done
            p.setPen(QPen(QColor(T.GREEN if (on or done) else T.LINE2), 2))
            p.setBrush(QColor(T.GREEN if done else (T.SEL if on else T.PANEL)))
            r = 7 if on else 5.5
            p.drawEllipse(QRectF(x - r, y - r, 2 * r, 2 * r))
            p.setPen(QColor(T.TEXT if on else T.MUTED))
            p.drawText(QRectF(x - 34, y + 10, 68, 18), Qt.AlignCenter, t(STEPS[i][1]))
        p.end()


class GuideCard(QWidget):
    action = Signal(str)
    stepChanged = Signal(int)

    def __init__(self):
        super().__init__()
        self.setObjectName("guide")
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 4, 0, 8)
        v.setSpacing(8)
        self.stepper = Stepper()
        self.stepper.picked.connect(self.go)
        v.addWidget(self.stepper)
        self.head = QLabel("")
        self.head.setStyleSheet("font-size: 17px; font-weight: 700;")
        v.addWidget(self.head)
        self.sub = QLabel("")
        self.sub.setObjectName("muted")
        self.sub.setWordWrap(True)
        v.addWidget(self.sub)
        self.btns = QVBoxLayout()
        self.btns.setSpacing(6)
        v.addLayout(self.btns)
        nav = QHBoxLayout()
        rtl = hasattr(i18n, "is_rtl") and i18n.is_rtl()
        self.prev = QPushButton(t("Back"))
        self.prev.setIcon(icon("chevron-right" if rtl else "chevron-left", T.TEXT, 15))
        self.prev.clicked.connect(lambda: self.go(self.cur - 1))
        nav.addWidget(self.prev)
        nav.addStretch()
        self.next = QPushButton(t("Next"))
        self.next.setObjectName("primary")
        self.next.setLayoutDirection(Qt.LeftToRight if rtl else Qt.RightToLeft)     # the arrow after the word
        self.next.setIcon(icon("chevron-left" if rtl else "chevron-right", T.ON, 15))
        self.next.clicked.connect(lambda: self.go(self.cur + 1))
        nav.addWidget(self.next)
        v.addLayout(nav)
        self.cur, self.done, self.marks = 0, set(), {}
        self._build()

    def _build(self):
        key, _lb, head, sub, acts = STEPS[self.cur]
        self.head.setText(t(head))
        self.sub.setText(t(sub))
        while self.btns.count():
            it = self.btns.takeAt(0)
            wd = it.widget()
            if wd is not None:                       # hide at once: deleteLater only runs on the next loop pass
                wd.hide()
                wd.deleteLater()
        for k, ic, text in acts:
            b = QPushButton(t(text))
            b.setObjectName("guideBtn")
            mark = self.marks.get(k)
            b.setIcon(icon("check" if mark else ic, T.GREEN if mark else T.TEXT, 17))
            b.setMinimumHeight(40)
            b.setStyleSheet("QPushButton#guideBtn { text-align: left; padding: 0 12px; font-size: 13px; }")
            b.clicked.connect(lambda _=False, a=k: self.action.emit(a))
            self.btns.addWidget(b)
        self.prev.setEnabled(self.cur > 0)
        last = self.cur == len(STEPS) - 1
        self.next.setVisible(not last)
        self.stepper.set(self.cur, self.done)

    def go(self, i):
        i = max(0, min(len(STEPS) - 1, i))
        if i > self.cur:
            self.done.update(range(self.cur, i))
        self.cur = i
        self._build()
        self.stepChanged.emit(i)

    def mark(self, key, on=True):
        """Tick an action as done (e.g. Stabilize turned on), so the step shows it."""
        if bool(self.marks.get(key)) != bool(on):
            self.marks[key] = bool(on)
            self._build()

    def reset(self):
        self.cur, self.done, self.marks = 0, set(), {}
        self._build()

    def key(self):
        return STEPS[self.cur][0]
