"""Background rendering for the photo editor, so the window never stalls while a photo develops.

- Only the newest request is rendered: dragging a slider never queues up stale work.
- While the mouse is held (a slider drag, a brush stroke) a lighter proxy is rendered; when the input
  settles the editor asks again at full display resolution (screen size x zoom, capped by the photo).
- Slow one-off stages - heal (LaMa / patch fill) and the object selector's image encoding - run here too,
  once, and are cached, so they never block typing or dragging."""
import copy
import time
import traceback

from PySide6.QtCore import QMutex, QThread, QWaitCondition, Signal

from . import photo as P
from . import photo_fx as FX


class PhotoRenderer(QThread):
    done = Signal(int, object, object, object, float)       # job id, original, developed, histogram, seconds
    status = Signal(str)                                     # "heal" / "select" while a slow stage runs, "" after

    def __init__(self):
        super().__init__()
        self._m = QMutex()
        self._c = QWaitCondition()
        self._job = None
        self._quit = False
        self.busy = False
        self._healed = {}                                    # (photo id, heal repr) -> healed source

    # ---------------------------------------------------------------- API (UI thread)
    def submit(self, jid, src, edit_dict, width, crop_open=False):
        self._m.lock()
        self._job = (jid, src, edit_dict, width, crop_open)
        self._c.wakeOne()
        self._m.unlock()

    def idle(self):
        self._m.lock()
        idle = self._job is None and not self.busy
        self._m.unlock()
        return idle

    def stop(self):
        self._m.lock()
        self._quit = True
        self._c.wakeOne()
        self._m.unlock()
        self.wait(3000)

    # ---------------------------------------------------------------- work (render thread)
    def healed(self, src, heal):
        """The photo with all heal strokes / removed objects / red-eye fixes applied, at source size, cached."""
        if not heal.active():
            return src
        key = (id(src), repr(heal.strokes), repr(heal.red_eyes), repr(getattr(heal, "objects", [])))
        if key not in self._healed:
            self.status.emit("heal")
            self._healed.clear()                             # one photo's heal at a time keeps memory low
            self._healed[key] = FX.heal(src, heal)
            self.status.emit("")
        return self._healed[key]

    def run(self):
        import cv2
        while True:
            self._m.lock()
            while self._job is None and not self._quit:
                self._c.wait(self._m)
            if self._quit:
                self._m.unlock()
                return
            jid, src, edit_dict, width, crop_open = self._job
            self._job = None
            self.busy = True
            self._m.unlock()
            t0 = time.perf_counter()
            try:
                ed = P.PhotoEdit.from_dict(copy.deepcopy(edit_dict))
                FX.set_object_source(src)
                if any(lc.kind == "object" and lc.points for lc in ed.locals) or (ed.fx.bg_blur > 0 and ed.fx.bg_points):
                    from . import segment
                    if segment.available() and not segment.is_embedded(src):
                        self.status.emit("select")
                        segment.embed(src)
                        self.status.emit("")
                base = self.healed(src, ed.heal)
                ed.heal = FX.Heal()                          # already applied on the source
                if crop_open:                                # the crop handles sit on the uncropped picture
                    ed.geom.crop = ()
                    ed.fx.frame = "none"
                h, w = base.shape[:2]
                sc = min(1.0, width / max(1, w))
                small = cv2.resize(base, (max(8, int(w * sc)), max(8, int(h * sc))), interpolation=cv2.INTER_AREA) if sc < 1 else base
                orig = cv2.resize(src, (small.shape[1], small.shape[0]), interpolation=cv2.INTER_AREA) if sc < 1 else src
                out = P.develop(small, ed, scale=sc)
                if out.shape[:2] != orig.shape[:2]:
                    orig = cv2.resize(orig, (out.shape[1], out.shape[0]), interpolation=cv2.INTER_AREA)
                hist = P.histogram(out)
                self.done.emit(jid, orig, out, hist, time.perf_counter() - t0)
            except Exception:
                traceback.print_exc()
                self.status.emit("")
            self._m.lock()
            self.busy = False
            self._m.unlock()
