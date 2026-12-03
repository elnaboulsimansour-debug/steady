"""UI motion physics: one shared spring driver. The master switch (Settings) makes everything snap instantly."""
import time

from PySide6.QtCore import QObject, QTimer

ENABLED = True


def set_enabled(v: bool):
    global ENABLED
    ENABLED = bool(v)


class _Driver(QObject):
    def __init__(self):
        super().__init__()
        self.items, self.last = [], 0.0
        self.timer = QTimer(self, interval=8)
        self.timer.timeout.connect(self.tick)

    def add(self, a):
        if a not in self.items:
            self.items.append(a)
        if not self.timer.isActive():
            self.last = time.perf_counter()
            self.timer.start()

    def tick(self):
        now = time.perf_counter()
        dt, self.last = min(0.04, now - self.last), now
        for a in list(self.items):
            try:
                done = a.step(dt)
            except RuntimeError:                 # its widget was deleted mid-animation
                done = True
            if done and a in self.items:
                self.items.remove(a)
        if not self.items:
            self.timer.stop()


_driver = None


def driver():
    global _driver
    if _driver is None:
        _driver = _Driver()
    return _driver


class Spring:
    """Damped spring toward a target. setter(value) is called every frame. Disabled -> jumps to the target."""

    def __init__(self, value, setter, k=260.0, c=24.0):
        self.x, self.v, self.t, self.setter, self.k, self.c = float(value), 0.0, float(value), setter, k, c

    def to(self, target, snap=False):
        self.t = float(target)
        if snap or not ENABLED:
            self.x, self.v = self.t, 0.0
            self.setter(self.x)
            return
        driver().add(self)

    def step(self, dt):
        for _ in range(4):
            h = dt / 4
            a = -self.k * (self.x - self.t) - self.c * self.v
            self.v += a * h
            self.x += self.v * h
        done = abs(self.x - self.t) < 0.002 and abs(self.v) < 0.02
        if done:
            self.x, self.v = self.t, 0.0
        self.setter(self.x)
        return done
