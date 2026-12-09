"""Voice-over: record your voice over the video from the playhead. A 3-2-1 count, the video plays (its own sound
muted so it does not leak into the microphone), and the take lands on the timeline as a sound at the point where
you started. Takes are saved as WAV files in Videos/Steady/Voice-overs so they are never lost."""
import os
import threading
import time
import wave

import numpy as np
from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QComboBox, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import i18n
from . import theme as T
from .dots import DotHeading
from .widgets import Toggle

t = i18n.t
SR = 48000
FOLDER = os.path.join(os.path.expanduser("~"), "Videos", "Steady", "Voice-overs")


def inputs():
    """[(index, name)] of microphones, or [] when sounddevice/PortAudio is missing."""
    try:
        import sounddevice as sd
        return [(i, d["name"]) for i, d in enumerate(sd.query_devices()) if d.get("max_input_channels", 0) > 0]
    except Exception:                                      # noqa
        return []


def save_wav(path, mono):
    pcm = (np.clip(mono, -1, 1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SR)
        f.writeframes(pcm.tobytes())


class Recorder:
    def __init__(self, device=None):
        self.device, self.chunks, self.level, self.stream, self.err = device, [], -90.0, None, ""
        self._lock = threading.Lock()

    def start(self):
        import sounddevice as sd

        def cb(data, frames, tinfo, status):               # noqa
            mono = data[:, 0].copy()
            with self._lock:
                self.chunks.append(mono)
            self.level = float(20 * np.log10(np.sqrt(np.mean(mono ** 2)) + 1e-9))
        self.stream = sd.InputStream(samplerate=SR, channels=1, dtype="float32", device=self.device, callback=cb,
                                     blocksize=1024)
        self.stream.start()

    def stop(self):
        if self.stream is not None:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:                              # noqa
                pass
            self.stream = None
        with self._lock:
            return np.concatenate(self.chunks) if self.chunks else np.zeros(0, np.float32)


class Meter(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(14)
        self.db = -90.0

    def set(self, db):
        self.db = db
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QColor(T.LINE))
        p.setBrush(QColor(T.SEL))
        p.drawRoundedRect(r, 6, 6)
        f = max(0.0, min(1.0, (self.db + 60) / 60))
        if f > 0:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#e5484d") if self.db > -3 else QColor(T.GREEN))
            p.drawRoundedRect(QRectF(r.x(), r.y(), r.width() * f, r.height()), 6, 6)
        p.end()


class VoiceOverSheet(QDialog):
    def __init__(self, w):
        super().__init__(w)
        from .widgets import pop_in
        pop_in(self)
        self.w = w
        self.setWindowTitle(t("Voice-over"))
        self.setObjectName("root")
        self.setModal(False)
        self.resize(440, 330)
        v = QVBoxLayout(self)
        v.setContentsMargins(26, 22, 26, 20)
        v.setSpacing(10)
        v.addWidget(DotHeading("Voice-over", cell=3.0))
        sub = QLabel(t("Records your voice from the playhead while the video plays. The take is added to the timeline."))
        sub.setObjectName("muted")
        sub.setWordWrap(True)
        v.addWidget(sub)
        self.mics = inputs()
        self.dev = QComboBox()
        for i, n in self.mics:
            self.dev.addItem(n, i)
        v.addWidget(self.dev)
        self.meter = Meter()
        v.addWidget(self.meter)
        row = QHBoxLayout()
        lb = QLabel(t("Clean the voice after recording"))
        lb.setObjectName("muted")
        row.addWidget(lb, 1)
        self.clean = Toggle(True)
        row.addWidget(self.clean)
        v.addLayout(row)
        self.big = QLabel("")
        self.big.setAlignment(Qt.AlignCenter)
        self.big.setFont(T.mono(26, True, 0))
        v.addWidget(self.big)
        v.addStretch()
        nav = QHBoxLayout()
        self.note = QLabel("")
        self.note.setObjectName("faint")
        self.note.setWordWrap(True)
        nav.addWidget(self.note, 1)
        self.rec = QPushButton(t("Record"))
        self.rec.setObjectName("primary")
        self.rec.setMinimumWidth(120)
        self.rec.clicked.connect(self.toggle)
        nav.addWidget(self.rec)
        v.addLayout(nav)
        self.r = None
        self.t0 = 0.0
        self.at = 0.0
        self.count = 0
        self.tick = QTimer(self, interval=60)
        self.tick.timeout.connect(self._tick)
        self.cd = QTimer(self, interval=1000)
        self.cd.timeout.connect(self._count)
        if not self.mics:
            self.rec.setEnabled(False)
            self.note.setText(t("No microphone found. Plug one in and open this again."))
        else:
            self._monitor()

    def _monitor(self):
        """Show the level before recording, so you can check the microphone works."""
        try:
            self.r = Recorder(self.dev.currentData())
            self.r.start()
            self.tick.start()
        except Exception as e:                             # noqa
            self.r = None
            self.note.setText(t("The microphone could not be opened.") + " " + str(e)[:120])

    def _tick(self):
        if self.r is not None:
            self.meter.set(self.r.level)
        if self.t0:
            s = time.perf_counter() - self.t0
            self.big.setText(f"{int(s // 60)}:{int(s % 60):02d}")

    def toggle(self):
        if self.t0:
            self.finish()
            return
        if self.cd.isActive():
            return
        self.count = 3
        self.big.setText("3")
        self.rec.setText(t("Stop"))
        self.cd.start()

    def _count(self):
        self.count -= 1
        if self.count > 0:
            self.big.setText(str(self.count))
            return
        self.cd.stop()
        w = self.w
        self.at = (w.cl.start + w.tl.value() / w.st.fps) if w.ready() else 0.0
        if self.r is not None:
            self.r.stop()                                  # drop the monitoring audio; the take starts now
        self.r = Recorder(self.dev.currentData())
        try:
            self.r.start()
        except Exception as e:                             # noqa
            self.note.setText(t("The microphone could not be opened.") + " " + str(e)[:120])
            self.rec.setText(t("Record"))
            return
        self.t0 = time.perf_counter()
        w._vo_mute = True
        if w.ready() and not w.playing:
            w.toggle_play()

    def finish(self):
        w = self.w
        mono = self.r.stop() if self.r is not None else np.zeros(0, np.float32)
        self.r = None
        self.t0 = 0.0
        w._vo_mute = False
        if w.playing:
            w.stop_play()
        self.rec.setText(t("Record"))
        self.big.setText("")
        if len(mono) < SR * 0.3:
            self.note.setText(t("That take was too short."))
            self._monitor()
            return
        os.makedirs(FOLDER, exist_ok=True)
        path = os.path.join(FOLDER, time.strftime("voice-over-%Y%m%d-%H%M%S.wav"))
        at, clean = self.at, self.clean.isChecked()

        def job(pr, cancel):
            buf = mono
            if clean:
                from . import audio_fx as AF
                try:
                    st = AF.clean_voice(np.stack([buf, buf], 1))
                    buf = st.mean(axis=1) if st.ndim == 2 else st
                except Exception:                          # noqa - keep the raw take
                    pass
            save_wav(path, buf)

        def done():
            if os.path.isfile(path):
                w.push_undo()
                w.project.sounds.append(dict(path=path, t=round(at, 3), vol=100))
                w.project.sounds.sort(key=lambda s: s["t"])
                w.say(t("VOICE-OVER ADDED"))
                w.tlw.update()
                self.note.setText(t("Added to the timeline. Saved in Videos > Steady > Voice-overs."))
        w.start("export", job, t("Saving the voice-over"), then=done)
        self._monitor()

    def done(self, r):
        self.cd.stop()
        self.tick.stop()
        if self.t0:
            self.finish()
        if self.r is not None:
            self.r.stop()
            self.r = None
        self.w._vo_mute = False
        super().done(r)
