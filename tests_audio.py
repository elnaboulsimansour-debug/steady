"""Audio: every one-click tool runs, loudness lands on target, tempo is found, the Audio studio edits and undoes,
and a clip's one-click tools reach the export command.

  python tests_audio.py      -> AUDIO PASS"""
import os
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
R = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, R)
sys.path.insert(0, os.path.join(R, "tools"))

import numpy as np  # noqa: E402

from steady import audio_fx as A  # noqa: E402


def song(bpm=120, secs=12, seed=0):
    rng = np.random.default_rng(seed)
    t = np.arange(int(A.SR * secs)) / A.SR
    per = 60 / bpm
    beat = (np.sin(2 * np.pi * 55 * t) * np.exp(-(t % per) * 12)).astype(np.float32) * 0.5
    voice = (np.sin(2 * np.pi * 220 * t + 3 * np.sin(2 * np.pi * 5 * t)) * (np.sin(2 * np.pi * 0.7 * t) > -0.2) * 0.2)
    noise = 0.01 * rng.standard_normal(len(t)) + 0.03 * np.sin(2 * np.pi * 50 * t)
    L = (beat + voice + noise).astype(np.float32)
    Rr = (beat + 0.6 * voice + noise).astype(np.float32)
    return np.stack([L, Rr], 1)


def main():
    ok = []
    buf = song()
    for k in A.CATALOGUE:
        out = A.apply(k, buf)
        assert out.ndim == 2 and out.shape[1] == 2 and len(out) > 0 and np.isfinite(out).all(), k
        if A.CATALOGUE[k][4]:
            assert abs(len(out) - len(buf)) < A.SR * 0.05, f"{k} changed the length"
    ok.append(f"TOOLS: all {len(A.CATALOGUE)} one-click tools run and keep the length when they should")
    for target in (-14, -16, -23):
        got = A.loudness(A.normalize_lufs(buf, target))["lufs"]
        assert abs(got - target) < 1.0, (target, got)
    ok.append("LOUDNESS: two-pass normalisation lands within 1 LU of -14 / -16 / -23 LUFS")
    hum_before = abs(np.fft.rfft(buf[:, 0])[int(50 * len(buf) / A.SR)])
    hum_after = abs(np.fft.rfft(A.apply("hum", buf)[:, 0])[int(50 * len(buf) / A.SR)])
    assert hum_after < hum_before * 0.2, "hum not removed"
    ok.append(f"HUM: 50 Hz cut by {20 * np.log10(hum_before / max(1e-9, hum_after)):.0f} dB")
    for bpm in (90, 120, 140):
        got, bt = A.beats(song(bpm, 12, bpm))
        assert abs(got - bpm) < 3, (bpm, got)
    ok.append("TEMPO: 90 / 120 / 140 BPM found within 3 BPM")
    sp = A.speed(buf, 1.5)
    assert abs(len(sp) / len(buf) - 1 / 1.5) < 0.02
    ok.append("SPEED: 1.5x is 2/3 the length (pitch kept)")
    # export chain for a clip
    from steady.core import audio_filter
    from steady.project import AudioRack
    r = AudioRack(gain_db=2, chain=["clean", "radio"])
    af = audio_filter(r, 10.0)
    assert "afftdn" in af and "highpass=f=300" in af and "volume=2" in af, af
    ok.append("CLIP: one-click tools on a clip become part of the export's audio filter")
    # the studio, headless
    from ui_shots import boot, pump
    app, w = boot()
    w.resize(1500, 900)
    w.show()
    path = os.path.join(tempfile.mkdtemp(), "song.wav")
    A.save(path, buf)
    w.show_audio_studio(path)
    pump(app, 0.5)
    st = w.audio_studio
    assert w.stack.currentIndex() == 2 and st.buf is not None and len(st.buf) == len(buf)
    n0 = len(st.buf)
    st.wave.sel = (A.SR * 2, A.SR * 5)
    st.cut()
    assert abs(len(st.buf) - (n0 - A.SR * 3)) < 2
    st.wave.sel = (A.SR * 1, A.SR * 3)
    st.apply("hall")
    t0 = time.time()
    while st.busy and time.time() - t0 < 30:
        pump(app, 0.1)
    assert st.history[-1].split(" · ")[0] == "Hall" and abs(len(st.buf) - (n0 - A.SR * 3)) < 2, "a reverb on a selection must not change the length"
    st.undo()
    st.undo()
    assert len(st.buf) == n0 and not st.history
    st.find_beats()
    assert st.wave.beats
    out = os.path.join(tempfile.mkdtemp(), "out.wav")
    A.save(out, st.buf)
    assert abs(len(A.load(out)) - n0) < 10
    ok.append("STUDIO: open, cut, reverb on a selection, undo twice, beats, save - all exact")
    # every key must be safe: Beta 1.0 (2) crashed on any key but Space / Delete (wrong Qt name for Undo)
    from PySide6.QtCore import Qt as _Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QApplication
    def key(k, mod=_Qt.NoModifier):
        QApplication.sendEvent(st, QKeyEvent(QKeyEvent.KeyPress, k, mod))
    for k in (_Qt.Key_A, _Qt.Key_Escape, _Qt.Key_Left, _Qt.Key_Right, _Qt.Key_Return, _Qt.Key_F1, _Qt.Key_Home):
        key(k)
    st.wave.sel = (A.SR * 1, A.SR * 2)
    n1 = len(st.buf)
    st.cut()
    key(_Qt.Key_Z, _Qt.ControlModifier)
    assert len(st.buf) == n1, "Ctrl+Z did not undo"
    key(_Qt.Key_Y, _Qt.ControlModifier)
    assert len(st.buf) == n1 - A.SR, "Ctrl+Y did not redo"
    pump(app, 0.2)
    ok.append("KEYS: letters, arrows, Esc, Enter, F1 are safe; Ctrl+Z undoes and Ctrl+Y redoes")
    # playback must not redraw every dot: the waveform is drawn once, then only the playhead moves
    wv = st.wave
    wv.repaint()
    first = wv._wkey
    t0 = time.time()
    for i in range(20):
        wv.play = int(len(st.buf) * i / 20)
        wv.repaint()
    per = (time.time() - t0) / 20 * 1000
    assert wv._wkey == first, "the waveform was rebuilt during playback"
    assert per < 60, f"a playback frame took {per:.0f} ms (it was ~110 ms before the cache)"
    ok.append(f"PLAYBACK: the waveform is cached; a playback frame takes {per:.0f} ms")
    w.shutdown()
    for line in ok:
        print("ok  ", line)
    print("AUDIO PASS")


if __name__ == "__main__":
    main()
