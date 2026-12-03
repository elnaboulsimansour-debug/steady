"""Headless helpers for driving the REAL app (used by tests and by the tutorial recorder)."""
import os, sys, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import cv2, numpy as np
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QApplication
from steady import theme as T


def boot(size=(1420, 880), **flags):
    from steady.app import Main
    from steady.settings import Store
    app = QApplication.instance() or QApplication([])
    T.load_fonts(); app.setStyleSheet(T.qss()); app.setFont(T.mono(12))
    st = Store(); st.q.clear()
    for k, v in flags.items():
        st.set(k, v)
    from steady import i18n
    i18n.load(flags.get("lang", "en"))
    i18n.install(app)
    if not getattr(app, "_i18n_filter", None):
        i18n.watch_windows(app)
    T.apply(flags.get("theme", "dark")); app.setStyleSheet(T.qss())
    w = Main(st); i18n.retranslate(w); w.resize(*size); w.show()
    return app, w


def wait_photo(app, w, timeout=120):
    """Wait for the background photo renderer (and any heal / smart-select work) to finish."""
    t = time.time()
    pump(app, 0.05)
    while not w.photo_idle() and time.time() - t < timeout:
        pump(app, 0.05)
    pump(app, 0.08)


def pump(app, t=0.3):
    e = time.time() + t
    while time.time() < e:
        app.processEvents(); time.sleep(0.01)


def wait_idle(app, w, timeout=280):
    t = time.time()
    while w.busy and time.time() - t < timeout:
        pump(app, 0.1)
    pump(app, 0.5)


def lasso_around_car(w, local_idx):
    a, _ = w.st.preview_frame(w._in_f + local_idx, w.store.get("preview_w"), w.st.plan_)
    m = ((a[:, :, 2] > 170) & (a[:, :, 1] < 70) & (a[:, :, 0] < 90)).astype(np.uint8)
    c = max(cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0], key=cv2.contourArea)
    hull = cv2.convexHull(c).reshape(-1, 2)
    cx, cy = hull.mean(0)
    return [QPointF(float(cx + (x - cx) * 1.12), float(cy + (y - cy) * 1.18)) for x, y in hull]


def lasso_around_subject(w, local_idx):
    """Outline around the moving subject: diff two STABILIZED preview frames (camera motion is
    already removed, so the mover pops out), else the synthetic red car, else a centered region."""
    pw = w.store.get("preview_w")
    a, _ = w.st.preview_frame(w._in_f + local_idx, pw, w.st.plan_)
    h, wd = a.shape[:2]
    try:
        b, _ = w.st.preview_frame(w._in_f + local_idx + 4, pw, w.st.plan_)
        g1 = cv2.GaussianBlur(cv2.cvtColor(a, cv2.COLOR_BGR2GRAY), (5, 5), 0)
        g2 = cv2.GaussianBlur(cv2.cvtColor(b, cv2.COLOR_BGR2GRAY), (5, 5), 0)
        m = (cv2.absdiff(g1, g2) > 16).astype(np.uint8) * 255
        m[: int(h * 0.06)] = 0; m[-int(h * 0.06):] = 0               # ignore border junk
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
        m = cv2.dilate(m, np.ones((7, 7), np.uint8))
        cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        c = max(cnts, key=cv2.contourArea)
        if cv2.contourArea(c) > 0.004 * h * wd:
            hull = cv2.convexHull(c).reshape(-1, 2).astype(np.float32)
            cx, cy = hull.mean(0)
            hull = np.stack([cx + (hull[:, 0] - cx) * 1.06, cy + (hull[:, 1] - cy) * 1.06], 1)
            if len(hull) > 20:                                        # keep the lasso drawable
                hull = hull[:: int(np.ceil(len(hull) / 20))]
            return [QPointF(float(x), float(y)) for x, y in hull]
    except Exception:
        pass
    try:
        return lasso_around_car(w, local_idx)
    except Exception:
        cx, cy, r = wd / 2, h / 2, min(wd, h) * 0.22
        return [QPointF(cx + r * np.cos(t), cy + r * 1.3 * np.sin(t)) for t in np.linspace(0, 2 * np.pi, 16, endpoint=False)]
