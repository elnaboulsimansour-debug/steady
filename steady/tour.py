"""The guided tour - Steady's tutorial, in the app itself (it replaced the tutorial video).

The tour drives the REAL window: it opens a sample video and a sample photo, switches panels, and for
most steps runs a short live demonstration (a slider moves, an object gets selected, a stone disappears)
while a spotlight sits on the control being explained. Every step can be clicked through by the user too:
the spotlight hole lets clicks through to the control underneath.

Controls: NEXT / BACK (or Right / Left), CHAPTERS to jump, Esc or SKIP to leave. Progress is remembered.

Step = dict(ch=chapter, title, text, target=callable -> QWidget | list of widgets | QRect | None,
            prepare=callable (puts the app in the right state), demo=callable(k in 0..1), demo_s=seconds,
            pad=spotlight padding)"""
import os
import time

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QRegion
from PySide6.QtWidgets import QApplication, QWidget

from . import i18n
from . import theme as T

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
SAMPLE_VIDEO = os.path.join(ASSETS, "samples", "sample_video.mp4")
SAMPLE_PHOTO = os.path.join(ASSETS, "samples", "sample_photo.jpg")


def _ease(k):
    k = min(1.0, max(0.0, k))
    return 1 - (1 - k) ** 3


def _wave(k, a, b):
    """a -> b -> a over k in 0..1 (a smooth there-and-back demo)."""
    import math
    return a + (b - a) * (0.5 - 0.5 * math.cos(k * 2 * math.pi))


class Tour(QWidget):
    finished = Signal()

    def __init__(self, win, steps, start=0):
        super().__init__(win)
        self.win, self.steps, self.i = win, steps, max(0, min(start, len(steps) - 1))
        self.setGeometry(win.rect())
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self._holes, self._holes_from, self._holes_to = [], [], []
        self._card = QRectF(0, 0, 420, 220)
        self._card_from = QRectF(self._card)
        self._card_to = QRectF(self._card)
        self._k = 1.0
        self._t_step = time.time()
        self._demo_t0 = None
        self._chapters_open = False
        self._buttons = {}
        self._tick = QTimer(self)
        self._tick.setInterval(16)
        self._tick.timeout.connect(self._step)
        self._tick.start()
        self.show()
        self.raise_()
        self.setFocus()
        QTimer.singleShot(0, lambda: self.go(self.i, first=True))

    # ---------------------------------------------------------------- navigation
    def go(self, i, first=False):
        if i < 0:
            return
        if i >= len(self.steps):
            self.finish()
            return
        self.i = i
        st = self.steps[i]
        self._demo_t0 = None
        try:
            if st.get("prepare"):
                st["prepare"]()
        except Exception as ex:                       # a step must never break the app
            print("tour prepare:", ex)
        QApplication.processEvents()
        QTimer.singleShot(260, self._aim)              # panels animate; aim once they have settled
        self._aim()
        self._t_step = time.time()
        if st.get("demo"):
            self._demo_t0 = time.time() + 0.9          # let the user read the title first
        try:
            self.win.store.set("tour_step", i)
        except Exception:
            pass

    def _target_rects(self):
        """One rect per target widget (in window coordinates), each scrolled into view first."""
        from PySide6.QtWidgets import QScrollArea
        st = self.steps[self.i]
        tg = st.get("target")
        try:
            tg = tg() if callable(tg) else tg
        except Exception:
            tg = None
        if tg is None:
            return []
        ws = tg if isinstance(tg, (list, tuple)) else [tg]
        out = []
        pad = st.get("pad", 8)
        bounds = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        for w in ws:
            if isinstance(w, (QRect, QRectF)):
                r = QRectF(w)
            elif isinstance(w, QWidget):
                if not w.isVisible() or w.width() < 2:
                    continue
                a = w.parentWidget()
                while a is not None:                      # bring it into view inside any scrolling panel
                    if isinstance(a, QScrollArea):
                        a.ensureWidgetVisible(w, 20, 40)
                        break
                    a = a.parentWidget()
                tl = w.mapTo(self.win, w.rect().topLeft())
                r = QRectF(tl.x(), tl.y(), w.width(), w.height())
            else:
                continue
            r = r.adjusted(-pad, -pad, pad, pad).intersected(bounds)
            if r.width() > 2 and r.height() > 2:
                out.append(r)
        return out

    def _target_rect(self):
        rs = self._target_rects()
        if not rs:
            return None
        u = QRectF(rs[0])
        for r in rs[1:]:
            u = u.united(r)
        return u

    def _aim(self):
        self.setGeometry(self.win.rect())
        rs = self._target_rects()
        c = QRectF(self.rect()).center()
        if not rs:
            rs_to = []
            anchor = QRectF(c.x(), c.y() - 40, 0, 0)
        else:
            rs_to = rs
            u = QRectF(rs[0])
            for r in rs[1:]:
                u = u.united(r)
            # a huge union (a button + the whole picture) would push the card off-screen: anchor to the first one
            anchor = rs[0] if u.width() * u.height() > self.width() * self.height() * 0.35 else u
        n = max(len(self._holes_to) if hasattr(self, "_holes_to") else 0, len(rs_to))
        cur = list(getattr(self, "_holes", []))
        self._holes_from = [cur[i] if i < len(cur) else (rs_to[i] if i < len(rs_to) else QRectF(c, c)) for i in range(n)]
        self._holes_to = [rs_to[i] if i < len(rs_to) else QRectF(self._holes_from[i].center(), self._holes_from[i].center())
                          for i in range(n)]
        self._card_from = QRectF(self._card)
        self._card_to = self._place_card(anchor)
        self._k = 0.0 if T.motion() else 1.0
        if not T.motion():
            self._holes = list(self._holes_to)
            self._card = QRectF(self._card_to)
        self._update_mask()

    def _place_card(self, hole):
        """Next to the anchor if there is room, never over any spotlight, always fully on screen."""
        W, H = self.width(), self.height()
        cw, ch = 440, self._card_height()
        m = 22
        bounds = QRectF(12, 12, W - 24, H - 24)
        holes = [h for h in self._holes_to if h.width() > 2]
        free = lambda c: bounds.contains(c) and not any(c.intersects(h) for h in holes)
        if hole.width() < 1:
            c = QRectF((W - cw) / 2, (H - ch) / 2, cw, ch)
            if free(c):
                return c
        cands = [QRectF(hole.right() + m, hole.center().y() - ch / 2, cw, ch),      # right
                 QRectF(hole.left() - m - cw, hole.center().y() - ch / 2, cw, ch),  # left
                 QRectF(hole.center().x() - cw / 2, hole.bottom() + m, cw, ch),     # below
                 QRectF(hole.center().x() - cw / 2, hole.top() - m - ch, cw, ch)]   # above
        if i18n.is_rtl():
            cands[0], cands[1] = cands[1], cands[0]
        for c in cands:                                   # slide a candidate inside the window if it pokes out
            c.moveLeft(min(max(c.left(), bounds.left()), bounds.right() - cw))
            c.moveTop(min(max(c.top(), bounds.top()), bounds.bottom() - ch))
            if free(c):
                return c
        # scan the window for any free spot, nearest the anchor first
        best, bd = None, 1e9
        for y in range(16, int(H - ch - 12), 24):
            for x in range(16, int(W - cw - 12), 24):
                c = QRectF(x, y, cw, ch)
                if free(c):
                    d = (c.center() - hole.center()).manhattanLength()
                    if d < bd:
                        best, bd = c, d
        return best or QRectF(W - cw - 16, H - ch - 16, cw, ch)

    def _card_height(self):
        st = self.steps[self.i]
        from PySide6.QtGui import QFontMetrics
        fm = QFontMetrics(T.ui_font(14))
        lines = fm.boundingRect(QRect(0, 0, 440 - 48, 2000), Qt.TextWordWrap, i18n.t(st["text"])).height()
        return 182 + lines + (0 if self.steps[self.i].get("demo") else -22)

    def _update_mask(self):
        """Clicks inside the spotlights reach the real controls (try it yourself)."""
        full = QRegion(self.rect())
        if self.steps[self.i].get("interactive", True):
            for r in self._holes_to:
                h = r.toAlignedRect()
                if h.width() > 4:
                    full = full.subtracted(QRegion(h))
        full = full.united(QRegion(self._card_to.toAlignedRect().adjusted(-12, -12, 12, 12)))   # the card is always on top
        self.setMask(full)

    def finish(self):
        self._tick.stop()
        try:
            self.win.store.set("guide_done", True)
            self.win.store.set("tour_step", 0)
        except Exception:
            pass
        self.hide()
        self.deleteLater()
        self.finished.emit()

    # ---------------------------------------------------------------- animation
    def _step(self):
        if self._k < 1.0:
            self._k = min(1.0, self._k + 16 / 340)
            e = _ease(self._k)
            lerp = lambda a, b: QRectF(a.x() + (b.x() - a.x()) * e, a.y() + (b.y() - a.y()) * e,
                                       a.width() + (b.width() - a.width()) * e, a.height() + (b.height() - a.height()) * e)
            self._holes = [lerp(a, b) for a, b in zip(self._holes_from, self._holes_to)]
            self._card = QRectF(self._card_from.x() + (self._card_to.x() - self._card_from.x()) * e,
                                self._card_from.y() + (self._card_to.y() - self._card_from.y()) * e,
                                self._card_to.width(), self._card_to.height())
        st = self.steps[self.i]
        if self._demo_t0 is not None and st.get("demo"):
            k = (time.time() - self._demo_t0) / max(0.2, st.get("demo_s", 2.4))
            if 0 <= k <= 1.0:
                try:
                    st["demo"](k)
                except Exception as ex:
                    print("tour demo:", ex)
                    self._demo_t0 = None
            elif k > 1.0:
                try:
                    st["demo"](1.0)
                except Exception:
                    pass
                self._demo_t0 = None
                QTimer.singleShot(50, self._aim)       # the demo may have moved things
        self.update()

    # ---------------------------------------------------------------- input
    def keyPressEvent(self, e):
        k = e.key()
        rtl = i18n.is_rtl()
        if k in (Qt.Key_Right, Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.go(self.i + (-1 if (rtl and k == Qt.Key_Right) else 1))
        elif k == Qt.Key_Left:
            self.go(self.i + (1 if rtl else -1))
        elif k == Qt.Key_Escape:
            self.finish()

    def mousePressEvent(self, e):
        pos = e.position()
        if self._chapters_open:
            for key, r in self._buttons.items():
                if key.startswith("ch:") and r.contains(pos):
                    self._chapters_open = False
                    self.go(int(key[3:]))
                    return
            self._chapters_open = False
            self.update()
            return
        for key, r in self._buttons.items():
            if r.contains(pos):
                if key == "next":
                    self.go(self.i + 1)
                elif key == "back":
                    self.go(self.i - 1)
                elif key == "skip":
                    self.finish()
                elif key == "chapters":
                    self._chapters_open = True
                    self.update()
                return

    def resizeEvent(self, e):
        QTimer.singleShot(0, self._aim)

    # ---------------------------------------------------------------- paint
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        st = self.steps[self.i]
        full = QPainterPath()
        full.addRect(QRectF(self.rect()))
        hole = QPainterPath()
        live = [h for h in self._holes if h.width() > 2 and h.height() > 2]
        for h in live:
            hole.addRoundedRect(h, 12, 12)
        p.fillPath(full.subtracted(hole), QColor(0, 0, 0, 168))
        pulse = 0.5 + 0.5 * __import__("math").sin((time.time() - self._t_step) * 3.2)
        for h in live:
            c = QColor(T.GREEN)
            for i, a in enumerate((140, 70, 30)):
                c.setAlpha(int(a * (0.6 + 0.4 * pulse)))
                p.setPen(QPen(c, 2.0 + i * 2.5))
                p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(h.adjusted(-i * 2, -i * 2, i * 2, i * 2), 12 + i * 2, 12 + i * 2)
        self._paint_card(p, st)
        if self._chapters_open:
            self._paint_chapters(p)

    def _paint_card(self, p, st):
        r = self._card
        ch_list = self._chapter_list()
        ci = next((n for n, (i0, _name) in enumerate(ch_list) if i0 <= self.i and (n + 1 == len(ch_list) or ch_list[n + 1][0] > self.i)), 0)
        p.setPen(Qt.NoPen)
        for i in range(5):
            p.setBrush(QColor(0, 0, 0, 30 - i * 5))
            p.drawRoundedRect(r.adjusted(-i * 2, -i * 2 + 6, i * 2, i * 2 + 6), 18 + i, 18 + i)
        p.setBrush(QColor(T.PANEL))
        p.setPen(QPen(QColor(T.LINE2), 1))
        p.drawRoundedRect(r, 16, 16)
        x, y, w = r.left() + 24, r.top() + 20, r.width() - 48
        # chapter + counter
        p.setPen(QColor(T.GREEN))
        p.setFont(T.mono(10, True, 2))
        chap = f"{ci + 1:02d}  ·  {i18n.t(st['ch'])}"
        p.drawText(QRectF(x, y, w, 18), Qt.AlignLeft | Qt.AlignVCenter, chap)
        p.setPen(QColor(T.FAINT))
        p.drawText(QRectF(x, y, w, 18), Qt.AlignRight | Qt.AlignVCenter, f"{self.i + 1} / {len(self.steps)}")
        # progress
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.TRACK))
        p.drawRoundedRect(QRectF(x, y + 26, w, 3), 1.5, 1.5)
        p.setBrush(QColor(T.GREEN))
        p.drawRoundedRect(QRectF(x, y + 26, w * (self.i + 1) / len(self.steps), 3), 1.5, 1.5)
        # title + text
        p.setPen(QColor(T.TEXT))
        p.setFont(T.ui_font(20, True))
        p.drawText(QRectF(x, y + 40, w, 32), Qt.AlignLeft | Qt.AlignVCenter, i18n.t(st["title"]))
        p.setPen(QColor(T.MUTED))
        p.setFont(T.ui_font(14))
        p.drawText(QRectF(x, y + 78, w, r.height() - 160), Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignTop, i18n.t(st["text"]))
        if st.get("demo"):
            p.setPen(QColor(T.FAINT))
            p.setFont(T.mono(9, True, 1.5))
            live = self._demo_t0 is not None and time.time() >= self._demo_t0
            p.drawText(QRectF(x, r.bottom() - 74, w, 16), Qt.AlignLeft | Qt.AlignVCenter,
                       i18n.t("WATCH  -  SHOWING IT LIVE") if live else i18n.t("TRY IT  -  THE HIGHLIGHTED CONTROL WORKS"))
        # buttons
        by = r.bottom() - 48
        self._buttons = {}
        bw = 112
        nx = QRectF(r.right() - 24 - bw, by, bw, 32)
        bk = QRectF(nx.left() - 10 - 92, by, 92, 32)
        sk = QRectF(x, by, 70, 32)
        chp = QRectF(sk.right() + 6, by, 104, 32)
        last = self.i == len(self.steps) - 1
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.GREEN))
        p.drawRoundedRect(nx, 10, 10)
        p.setPen(QColor(T.ON))
        p.setFont(T.mono(11, True, 1.5))
        p.drawText(nx, Qt.AlignCenter, i18n.t("FINISH") if last else i18n.t("NEXT"))
        if self.i > 0:
            p.setPen(QPen(QColor(T.LINE2), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(bk, 10, 10)
            p.setPen(QColor(T.TEXT))
            p.drawText(bk, Qt.AlignCenter, i18n.t("BACK"))
            self._buttons["back"] = bk
        p.setPen(QColor(T.FAINT))
        p.setFont(T.mono(10, True, 1.2))
        p.drawText(sk, Qt.AlignLeft | Qt.AlignVCenter, i18n.t("SKIP"))
        p.drawText(chp, Qt.AlignLeft | Qt.AlignVCenter, i18n.t("CHAPTERS"))
        self._buttons.update(next=nx, skip=sk, chapters=chp)

    def _chapter_list(self):
        out = []
        for i, st in enumerate(self.steps):
            if not out or out[-1][1] != st["ch"]:
                out.append((i, st["ch"]))
        return out

    def _paint_chapters(self, p):
        chs = self._chapter_list()
        r = self._card
        h = 36 * len(chs) + 24
        box = QRectF(r.left(), max(12, r.top() - h - 10), r.width(), h)
        if box.top() < 12:
            box.moveTop(r.bottom() + 10)
        p.setPen(QPen(QColor(T.LINE2), 1))
        p.setBrush(QColor(T.PANEL2))
        p.drawRoundedRect(box, 14, 14)
        for n, (i0, name) in enumerate(chs):
            rr = QRectF(box.left() + 12, box.top() + 12 + n * 36, box.width() - 24, 32)
            cur = i0 <= self.i and (n + 1 == len(chs) or chs[n + 1][0] > self.i)
            if cur:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(T.SEL))
                p.drawRoundedRect(rr, 8, 8)
            p.setPen(QColor(T.GREEN if cur else T.TEXT))
            p.setFont(T.mono(11, True, 1.2))
            p.drawText(rr.adjusted(12, 0, -12, 0), Qt.AlignLeft | Qt.AlignVCenter, f"{n + 1:02d}   {i18n.t(name)}")
            self._buttons[f"ch:{i0}"] = rr


# ===================================================================================== the script
def build_steps(w):
    """Every step of the tour, written against the real window `w` (steady.app.Main)."""
    from .photo_panel import TABS
    pp = w.photo_p

    def home():
        w.go_home() if hasattr(w, "go_home") else None

    def open_video():
        if not (w.cl is not None and w.cl.take.path == SAMPLE_VIDEO):
            w.new_project(SAMPLE_VIDEO)
            t0 = time.time()
            while w.busy and time.time() - t0 < 60:
                QApplication.processEvents()
                time.sleep(0.02)

    def open_photo():
        if not (w.cl is not None and getattr(w.cl.take, "photo", "") == SAMPLE_PHOTO):
            w.new_project(SAMPLE_PHOTO)
            t0 = time.time()
            while w.busy and time.time() - t0 < 30:
                QApplication.processEvents()
                time.sleep(0.02)

    def rail(key):
        def f():
            open_video()
            w.rail_picked(key)
        return f

    def tab(name, also=None):
        def f():
            open_photo()
            pp.show_tab(TABS.index(name))
            if also:
                also()
        return f

    def slide(sl, a, b):
        def demo(k):
            sl.setValue(int(round(_wave(k, a, b))))
        return demo

    def slide_to(sl, a, b):
        def demo(k):
            sl.setValue(int(round(a + (b - a) * _ease(k))))
        return demo

    def psl(key):
        return lambda: pp.sliders[key]

    def sample_click(tool_button, x, y):
        """Arm a photo click tool and click (x, y) of the sample photo once, mid-demo."""
        state = {"done": False}

        def demo(k):
            if k > 0.25 and not state["done"]:
                state["done"] = True
                if not tool_button.isChecked():
                    tool_button.setChecked(True)
                w._photo_painted(x, y)
        return demo

    def orig_demo(k):
        w.pv.set_original(0.2 < k < 0.75)

    steps = [
        # ------------------------------------------------------------ welcome
        dict(ch="Welcome", title="Welcome to Steady",
             text="A short tour of every tool, done on real files inside the app. Next (or the Right arrow) goes on, "
                  "Back returns, Chapters jumps, Esc leaves. You can take the tour again any time from Home.",
             prepare=home, target=None),
        dict(ch="Welcome", title="Two workspaces", text="Steady is a video editor And a photo editor. Pick one here - "
             "or simply drop a file anywhere on the window.", prepare=home, target=lambda: [w.home.c_open, w.home.c_photo]),
        dict(ch="Welcome", title="Every shortcut on one sheet", text="Press ? or F1 anywhere to see every keyboard "
             "shortcut. Ctrl+Z undoes anything, in both workspaces.", prepare=home, target=lambda: w.home.c_keys),
        dict(ch="Welcome", title="Search everything", text="Search (or Ctrl+K) finds any tool, look, effect, transition or "
             "setting by name and runs it. Type a few letters - 'grain', 'portrait', 'teal'.", prepare=home,
             target=lambda: w.b_search),
        # ------------------------------------------------------------ the editor
        dict(ch="The editor", title="The preview", text="Your clip, live. Scroll to zoom in, double-click for 100%, "
             "hold Space and drag to look around a zoomed picture.", prepare=open_video, target=lambda: w.pv, pad=0,
             demo=lambda k: w.pv.set_zoom(1.0 + 1.6 * (0.5 - 0.5 * __import__("math").cos(k * 6.283))), demo_s=3.0),
        dict(ch="The editor", title="Compare with the original", text="Hold Before - or the \\ key - to see the picture "
             "before your changes. Tap it to keep it on. It fades, so your eye can follow what changed.", prepare=open_video,
             target=lambda: w.b_orig, demo=orig_demo, demo_s=2.6),
        dict(ch="The editor", title="The timeline", text="Your clips in order. Drag an edge to trim, drop more files to add "
             "them, S splits at the playhead, Space plays.", prepare=open_video, target=lambda: [w.tlw, w.playbtn]),
        dict(ch="The editor", title="The tool rail", text="Every tool in the order you usually need it. Click one and the "
             "panel on the right becomes that tool.", prepare=open_video, target=lambda: w.rail),
        # ------------------------------------------------------------ stabilize
        dict(ch="Stabilize", title="Only when you ask", text="Steady never changes your shot by itself. Switch "
             "stabilization on and it measures the camera's motion, then smooths it.", prepare=rail("stabilize"),
             target=lambda: w.stab_on, demo=lambda k: (w.stab_on.setChecked(True) if k > 0.3 and not w.stab_on.isChecked() else None),
             demo_s=1.2),
        dict(ch="Stabilize", title="Smoothness", text="Low keeps the camera operator's intent; high glides like a gimbal. "
             "Hold Before to compare at any setting.", prepare=rail("stabilize"), target=lambda: w.sm,
             demo=lambda k: slide(w.sm, 55, 92)(k), demo_s=3.0),
        dict(ch="Stabilize", title="The edges", text="A steadied frame moves, so its edges need care: Crop zooms in just "
             "enough, Keep shows them, Fill rebuilds them from neighbouring frames (with AI where needed).",
             prepare=rail("stabilize"), target=lambda: w.edges),
        dict(ch="Stabilize", title="Watch it work", text="While a clip is analysed you see what Steady sees: green dots are the "
             "points it follows, amber crosses are things moving on their own that it ignores, and the camera path fills in, "
             "as filmed against steadied.", prepare=open_video, target=lambda: w.pv),
        dict(ch="Stabilize", title="Lock onto a subject", text="Draw around a person or an object and Steady keeps it still "
             "- or keeps it centred - for the whole clip.", prepare=open_video, target=lambda: w.rail.buttons.get("subject")),
        dict(ch="AI", title="AI tools, all on one page", text="Every AI tool in one place: cut the ums and pauses, "
             "remove the background, clone the look of a photo, every format at once, find the boring parts and more. "
             "The ones marked Only in Steady you will not find in other editors. All of it runs on this computer.",
             prepare=rail("ai"), target=lambda: w.rail.buttons.get("ai")),
        # ------------------------------------------------------------ colour
        dict(ch="Colour", title="Looks", text="39 finished looks - film stocks, cinema grades and one-click recipes like Shining "
             "lights, Anamorphic and HDR pop - each shown live on your own frame. Pick one, then set how strong it is.",
             prepare=rail("colour"), target=lambda: w.g_looks,
             demo=lambda k: w.g_looks._pick(["Silver 400", "Moonlight", "Blockbuster", "Portrait 400"][min(3, int(k * 4))]),
             demo_s=3.2),
        dict(ch="Colour", title="Fine-tune", text="Exposure, contrast, white balance, saturation and more. Every slider is "
             "live while you drag.", prepare=rail("colour"), target=lambda: list(w.g_sliders.values())[:6],
             demo=lambda k: slide(list(w.g_sliders.values())[0], 0, 35)(k), demo_s=2.6),
        dict(ch="Colour", title="Effects", text="Star filter, anamorphic streaks, lens flare, god rays, HDR scape, Orton glow, real "
             "film grain, halation, VHS, glitch and more. They stack on top of any look.",
             prepare=rail("fx"), target=lambda: list(w.fx_sliders.values())[:6],
             demo=lambda k: slide(w.fx_sliders["grain"], 0, 45)(k), demo_s=2.6),
        dict(ch="Colour", title="Grade just one area", text="A mask limits the change - colour, blur, darken, brighten - to an "
             "ellipse, a rectangle or a shape you draw. Drag it in the preview.", prepare=rail("colour"),
             target=lambda: [w.m_on, w.m_shape, w.m_fx]),
        # ------------------------------------------------------------ titles + clips
        dict(ch="Titles and clips", title="Titles", text="Type a title, pick from 90 fonts and one of 27 animations, give it real 3D depth, "
             "then drag it into place - or pin it to something that moves and it follows.", prepare=lambda: (open_video(), w.rail_picked("text")),
             target=lambda: w.morph),
        dict(ch="Titles and clips", title="Transitions and moves", text="54 transitions between clips, and 19 clip "
             "moves - slow push, Ken Burns, crash zoom, whip in, beat pulse.", prepare=rail("clip"), target=lambda: [w.trans_seg, w.anim_seg]),
        dict(ch="Titles and clips", title="Speed and ramps", text="Slow motion, speed-ups and speed curves - bullet time, hero "
             "moment, freeze frame. Slow parts are frame-blended so they stay smooth.", prepare=rail("clip"),
             target=lambda: list(w.ramp_btns.values())),
        dict(ch="Titles and clips", title="The audio studio", text="Select a clip's sound for one-click fixes - clean voice, "
             "remove noise or hum, radio, reverb - or open it in the Audio studio to cut, measure loudness and find the beat.",
             prepare=lambda: (open_video(), w.set_context("audio", w.cur)), target=lambda: w.audio_p),
        dict(ch="Titles and clips", title="Reframe for social", text="Turn a wide shot into 9:16 for Reels and Shorts or 1:1 "
             "for the feed. The frame glides with your subject.", prepare=rail("frame"), target=lambda: w.morph),
        dict(ch="Titles and clips", title="Pro tools", text="Switch to Pro in the top bar for the media bin, track headers, "
             "Clone Vibe (copy the colour of a reference), Words (edit by deleting words from the transcript), Pacing, "
             "Branches and the project as text.", prepare=open_video, target=lambda: w.mode_seg),
        dict(ch="Titles and clips", title="Auto captions", text="Captions listens to your clip on this computer and "
             "writes what is said as timed captions. Restyle them like any title.", prepare=open_video,
             target=lambda: w.b_captions),
        # ------------------------------------------------------------ export
        dict(ch="Export", title="AI upscale", text="A neural network runs on your own PC and makes a small clip sharper "
             "and larger - nothing is uploaded.", prepare=rail("output"), target=lambda: w.up),
        dict(ch="Export", title="Export", text="Press Export (or Ctrl+E), pick where the video is going - YouTube, "
             "Reels, WhatsApp - and go. Long exports keep going while you work on something else.", prepare=rail("output"),
             target=lambda: w.go),
        # ------------------------------------------------------------ photo
        dict(ch="Photo", title="The photo workspace", text="Open a photo and Steady becomes a darkroom. Your photos replace "
             "the timeline; drop more to add them, click one to switch.", prepare=tab("LIGHT"), target=lambda: w.strip),
        dict(ch="Photo", title="Read the light", text="The histogram shows shadows to highlights as you edit; a corner lights "
             "up when detail clips to pure black or white.", prepare=tab("LIGHT"), target=lambda: pp.hist),
        dict(ch="Photo", title="Nine tabs", text="Looks, Light, Colour, Detail, Effects, Masks, Retouch, Geometry and History - "
             "or press 1 to 9.", prepare=tab("LIGHT"), target=lambda: pp.tabs),
        dict(ch="Photo", title="Looks on your photo", text="The same 39 looks plus the classic presets, rendered on your photo. "
             "The strength slider makes any look gentler.", prepare=tab("LOOKS"), target=lambda: pp.looks,
             demo=lambda k: pp.looks._pick(["Noir", "Moody forest", "Gold 200"][min(2, int(k * 3))]), demo_s=3.0),
        dict(ch="Photo", title="Light", text="Start with Auto or a preset, then shape it: exposure, contrast, highlights, "
             "shadows, whites, blacks, white balance and a tone curve.", prepare=tab("LIGHT"),
             target=lambda: [pp.sliders["g_exposure"], pp.sliders["g_highlights"], pp.sliders["g_shadows"]],
             demo=lambda k: (slide(pp.sliders["g_shadows"], 0, 45)(k), slide(pp.sliders["g_highlights"], 0, -45)(k)), demo_s=3.0),
        dict(ch="Photo", title="Colour", text="An eight-band colour mixer, and three-way grading: give shadows, midtones and "
             "highlights each their own tint.", prepare=tab("COLOUR"), target=lambda: [pp.region, pp.sliders["w_hue"], pp.sliders["w_sat"]],
             demo=lambda k: (pp.sliders["w_hue"].setValue(210), slide(pp.sliders["w_sat"], 0, 45)(k)), demo_s=3.0),
        dict(ch="Photo", title="Detail and effects", text="Texture, clarity, dehaze, sharpening and noise reduction - then "
             "film grain, halation, mist, light leaks, glow, HDR, Drama, lens blur and frames under Effects.", prepare=tab("DETAIL"),
             target=lambda: [pp.sliders["f_texture"], pp.sliders["f_dehaze"]],
             demo=lambda k: slide(pp.sliders["f_dehaze"], 0, 50)(k), demo_s=2.6),
        dict(ch="Photo", title="Portrait mode", text="Press Click Subject and click a person or an object: it stays sharp and the "
             "background melts into soft, round bokeh - more the further it is from the subject.", prepare=tab("FX"),
             target=lambda: [pp.b_portrait, w.pv], pad=4, demo=sample_click(pp.b_portrait, 0.655, 0.47), demo_s=2.5),
        # ------------------------------------------------------------ masks
        dict(ch="Masks", title="Click an object", text="Press Click Object, then click anything in the photo: AI finds its exact "
             "outline. Click again to add a part, Alt+click to take one away.", prepare=tab("LOCAL"),
             target=lambda: [pp.b_select, w.pv], pad=4, demo=sample_click(pp.b_select, 0.655, 0.47), demo_s=2.5),
        dict(ch="Masks", title="See what you are changing", text="While you adjust a mask it glows on the photo, then fades "
             "away. Show Mask (or M) keeps it visible.", prepare=tab("LOCAL"), target=lambda: [pp.b_showmask, w.pv], pad=4,
             demo=lambda k: slide(pp.sliders["la_exposure"], 0, 45)(k), demo_s=3.0),
        dict(ch="Masks", title="Soft, not sharp", text="Softness lets a mask fade out gradually instead of stopping at a hard "
             "line; Strength applies the whole adjustment just a little.", prepare=tab("LOCAL"),
             target=lambda: [pp.sliders["lc_soft"], pp.sliders["lc_amount"]],
             demo=lambda k: slide(pp.sliders["lc_soft"], 8, 70)(k), demo_s=3.0),
        dict(ch="Masks", title="Every kind of mask", text="Radial and linear gradients, a brush, a brightness range or a colour "
             "range. Stack as many as you like - each has its own sliders.", prepare=tab("LOCAL"),
             target=lambda: [pp.local_kind, pp.local_list]),
        # ------------------------------------------------------------ retouch
        dict(ch="Retouch", title="Remove anything", text="Press Click TO Remove and click a person, a sign, a stone: Steady finds "
             "it and paints in what should be behind it.", prepare=tab("RETOUCH"),
             target=lambda: [pp.b_remove, w.pv], pad=4, demo=sample_click(pp.b_remove, 0.655, 0.47), demo_s=2.0),
        dict(ch="Retouch", title="Heal, red-eye, control points", text="Paint over small things with the heal brush, fix red "
             "eyes with a click, and drop control points to brighten or saturate one spot.", prepare=tab("RETOUCH"),
             target=lambda: [pp.b_heal, pp.b_eye, pp.b_point]),
        dict(ch="Retouch", title="Crop and straighten", text="Aspect ratios, straighten, rotate and flip - plus lens corrections "
             "and perspective for leaning buildings.", prepare=tab("GEOM"), target=lambda: pp.stack),
        # ------------------------------------------------------------ history + save
        dict(ch="History", title="Undo anything", text="Ctrl+Z and Ctrl+Y step through every change. Name a version with "
             "Snapshot, and Sync All copies a look to every open photo.", prepare=tab("HISTORY"), target=lambda: pp.stack),
        dict(ch="History", title="Save at full resolution", text="Save Photo renders from the original file - JPG, PNG or "
             "TIFF, with resize, sharpening and a watermark if you want.", prepare=tab("HISTORY"), target=lambda: w.go_img),
        # ------------------------------------------------------------ yours
        dict(ch="Make it yours", title="Language, look and speed", text="Settings, in the More menu: "
             "11 languages; the Dark or Light theme; Eco mode for older laptops.", prepare=lambda: None,
             target=lambda: w.b_more),
        dict(ch="Make it yours", title="That's the tour", text="Open your own video or photo to start. The tour is always one "
             "click away on Home, and ? shows every shortcut.", prepare=home, target=None),
    ]
    return steps
