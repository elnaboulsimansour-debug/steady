"""Tiny filmstrip thumbnails for the timeline, decoded once in the background and cached per file."""
import os
import threading

import cv2
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QImage, QPixmap

H = 44                      # thumbnail height in px; width follows the aspect ratio
MAX_PER_CLIP = 14


class ThumbCache(QObject):
    """ready(path) fires when a file's strip has been decoded."""
    ready = Signal(str)

    def __init__(self):
        super().__init__()
        self._strips = {}
        self._busy = set()
        self._lock = threading.Lock()

    def get(self, path):
        """Decoded frames for this file, or () while they are still being read. Pixmaps are made here, on the GUI
        thread (QPixmap must not be created in a worker thread - it can crash on Windows)."""
        st = self._strips.get(path, ())
        if st and isinstance(st[0], QImage):
            st = tuple(QPixmap.fromImage(im) for im in st)
            self._strips[path] = st
        return st

    def request(self, path, n=MAX_PER_CLIP):
        if not path or path in self._strips:
            return
        with self._lock:
            if path in self._busy:
                return
            self._busy.add(path)
        threading.Thread(target=self._work, args=(path, n), daemon=True).start()

    def _work(self, path, n):
        out = []
        try:
            cap = cv2.VideoCapture(path)
            total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            if total > 0:
                for k in range(n):
                    cap.set(cv2.CAP_PROP_POS_FRAMES, int(total * (k + 0.5) / n))
                    ok, f = cap.read()
                    if not ok:
                        break
                    h, w = f.shape[:2]
                    tw = max(2, int(round(w * H / max(1, h))))
                    f = cv2.resize(f, (tw, H), interpolation=cv2.INTER_AREA)
                    img = QImage(f.data, tw, H, 3 * tw, QImage.Format_BGR888).copy()
                    out.append(img)
            cap.release()
        except Exception:
            out = []
        self._strips[path] = tuple(out)
        with self._lock:
            self._busy.discard(path)
        self.ready.emit(path)


CACHE = ThumbCache()


class WaveCache(QObject):
    """Sound peaks per file for the timeline's audio row: 50 peak values per second, 0..1, decoded by ffmpeg in the
    background. get() returns None while decoding, () for a file without sound."""
    ready = Signal(str)
    RATE = 50

    def __init__(self):
        super().__init__()
        self._peaks, self._busy, self._lock = {}, set(), threading.Lock()

    def get(self, path):
        return self._peaks.get(path)

    def request(self, path):
        if not path or path in self._peaks:
            return
        with self._lock:
            if path in self._busy:
                return
            self._busy.add(path)
        threading.Thread(target=self._work, args=(path,), daemon=True).start()

    def _work(self, path):
        import subprocess
        import numpy as np
        peaks = ()
        try:
            from .core import ffmpeg_path
            ff = ffmpeg_path()
            if ff:
                sr = 4000
                r = subprocess.run([ff, "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"],
                                   capture_output=True, timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                a = np.frombuffer(r.stdout, np.int16).astype(np.float32) / 32768.0
                hop = sr // self.RATE
                n = len(a) // hop
                if n > 0:
                    pk = np.abs(a[:n * hop]).reshape(n, hop).max(1)
                    top = float(np.percentile(pk, 99.5)) or 1.0
                    peaks = np.clip(pk / max(top, 1e-4), 0, 1) ** 0.7
                    if float(pk.max()) < 1e-4:
                        peaks = np.zeros(n, np.float32)
        except Exception:
            peaks = ()
        self._peaks[path] = peaks
        with self._lock:
            self._busy.discard(path)
        self.ready.emit(path)


WAVES = WaveCache()
