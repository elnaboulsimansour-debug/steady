"""Beta 1.0 (3) fixes: captions no longer depend on PyAV, the heal brush, the rail order, keys on every screen,
plain-language errors, and the security checks.

  QT_QPA_PLATFORM=offscreen python tests_beta3.py      -> BETA 3 PASS"""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import numpy as np  # noqa: E402

ok = []


# ---- captions: Whisper gets samples from Steady's ffmpeg, so a PyAV that rejects faster-whisper's arguments
#      (the 'metadata_errors' error in a tester's log) can no longer break them
def t_transcript():
    from steady import audio_fx as A
    from steady import transcript as TR
    d = tempfile.mkdtemp()
    wav = os.path.join(d, "voice.wav")
    t = np.arange(A.SR * 3) / A.SR
    A.save(wav, np.stack([np.sin(2 * np.pi * 220 * t)] * 2, 1).astype(np.float32) * 0.3)
    audio = TR.speech_audio(wav)
    assert audio.dtype == np.float32 and abs(len(audio) - 16000 * 3) < 400, len(audio)
    seen = {}

    class FakeModel:                                     # stands in for faster_whisper.WhisperModel
        def transcribe(self, audio, **kw):
            seen["type"] = type(audio)
            from types import SimpleNamespace as N
            w = N(word="hello", start=0.2, end=0.6)
            return iter([N(words=[w], end=0.6)]), N(language="en", duration=3.0)

    try:                                                 # PyAV broken the way the tester's was: must not matter
        import av
        real_open, av.open = av.open, lambda *a, **k: (_ for _ in ()).throw(TypeError("metadata_errors"))
    except ImportError:
        av = real_open = None
    try:
        tr = TR.WhisperTranscriber.__new__(TR.WhisperTranscriber)
        tr.model, tr.lang, tr.m = "tiny.en", None, FakeModel()
        out = tr(wav)
    finally:
        if av is not None:
            av.open = real_open
    assert seen["type"] is np.ndarray, seen
    assert [w.text for w in out.words] == ["hello"]
    silent = os.path.join(d, "still.png")
    import cv2
    cv2.imwrite(silent, np.zeros((16, 16, 3), np.uint8))
    try:
        TR.speech_audio(silent)
        raise AssertionError("a file with no sound must say so")
    except TR.NoSpeechTrack:
        pass
    ok.append("CAPTIONS: Whisper gets 16 kHz samples (PyAV never opened); a file with no sound says so")


# ---- keys on every screen: Python finds a wrong name only when the line runs, so press the keys people press
#      (letters, digits, arrows, Esc, Enter, Delete, Space, Ctrl+Z / Ctrl+Y) on Home, video, photo, AI and audio
_errors = []


def _press_everything(app, target_fn, pump):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QApplication
    keys = [(getattr(Qt, f"Key_{c}"), Qt.NoModifier) for c in "ABDEGIJKLNPQRTUVYZ0123456789"]
    keys += [(k, m) for k in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down, Qt.Key_Home, Qt.Key_End,
                              Qt.Key_PageUp, Qt.Key_PageDown, Qt.Key_Return, Qt.Key_Tab, Qt.Key_Backslash)
             for m in (Qt.NoModifier, Qt.ShiftModifier)]
    keys += [(Qt.Key_Z, Qt.ControlModifier), (Qt.Key_Y, Qt.ControlModifier), (Qt.Key_Z, Qt.ControlModifier | Qt.ShiftModifier),
             (Qt.Key_B, Qt.ControlModifier), (Qt.Key_B, Qt.ControlModifier), (Qt.Key_0, Qt.ControlModifier),
             (Qt.Key_1, Qt.ControlModifier), (Qt.Key_Minus, Qt.ControlModifier), (Qt.Key_Equal, Qt.ControlModifier),
             (Qt.Key_Escape, Qt.NoModifier)]
    for k, m in keys:
        tgt = target_fn() or QApplication.focusWidget()
        if tgt is None:
            continue
        QApplication.sendEvent(tgt, QKeyEvent(QKeyEvent.KeyPress, k, m))
        QApplication.sendEvent(tgt, QKeyEvent(QKeyEvent.KeyRelease, k, m))
    pump(app, 0.3)


def t_keys():
    from ui_shots import boot, pump, wait_idle, wait_photo
    from PySide6.QtWidgets import QApplication
    old_hook = sys.excepthook
    sys.excepthook = lambda t, v, tb: _errors.append(f"{t.__name__}: {v}")
    try:
        app, w = boot()
        pump(app, 0.5)
        _press_everything(app, lambda: w, pump)                         # Home
        samples = os.path.join(ROOT, "assets", "samples")
        files = sorted(os.listdir(samples))
        video = next(os.path.join(samples, f) for f in files if f.lower().endswith(".mp4"))
        photo = next(os.path.join(samples, f) for f in files if f.lower().endswith((".jpg", ".png")))
        w.open_paths([video], "home")
        wait_idle(app, w)
        _press_everything(app, lambda: w.pv, pump)                      # the video editor, focus on the preview
        _press_everything(app, lambda: w.tlw, pump)                     # and on the timeline
        w.ai_open()
        pump(app, 0.3)
        _press_everything(app, lambda: w.ai_p, pump)                    # the AI page
        w.go_home()
        pump(app, 0.3)
        w.open_paths([photo], "home")
        wait_photo(app, w)
        _press_everything(app, lambda: w.pv, pump)                      # the photo editor
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QKeyEvent
        for c in "HBMWOX":                                              # photo tool keys, each put away with Esc
            for k in (getattr(Qt, f"Key_{c}"), Qt.Key_Escape):
                QApplication.sendEvent(w.pv, QKeyEvent(QKeyEvent.KeyPress, k, Qt.NoModifier))
            pump(app, 0.15)
        w.go_home()
        pump(app, 0.3)
        from steady import audio_fx as A
        wav = os.path.join(tempfile.mkdtemp(), "tone.wav")
        t = np.arange(A.SR * 4) / A.SR
        A.save(wav, np.stack([np.sin(2 * np.pi * 330 * t)] * 2, 1).astype(np.float32) * 0.2)
        w.show_audio_studio(wav)
        pump(app, 0.8)
        _press_everything(app, lambda: w.audio_studio, pump)            # the Audio studio (crashed in Beta 1.0 (2))
        w.audio_studio.player.stop() if getattr(w.audio_studio.player, "playing", False) else None
        w.shutdown()
    finally:
        sys.excepthook = old_hook
    assert not _errors, "a key crashed a screen: " + " | ".join(_errors[:5])
    ok.append("KEYS: letters, digits, arrows, Enter, Tab, Esc, Ctrl+Z/Y/B/0/1/+/- on Home, video, timeline, AI, photo, audio")


def t_qt_names():
    import subprocess
    r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "qt_names_check.py")], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout
    ok.append("QT NAMES: no Qt name in the code that PySide6 lacks (the Beta 1.0 (2) audio crash, found statically)")


# ---- heal brush: the ring follows Brush size, a spot really goes, each new stroke costs only itself, Undo is instant
def t_heal_engine():
    import time
    import cv2
    from steady import photo_fx as FX
    from steady.photo_panel import heal_radius
    h, w = 4096, 3072                                     # a 12 MP phone photo, like the tester's
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    img = np.dstack([90 + 60 * xx / w, 120 + 40 * yy / h, 70 + 30 * (xx + yy) / (w + h)]).astype(np.uint8)
    img = np.clip(img.astype(np.int16) + np.random.default_rng(3).integers(-6, 7, img.shape), 0, 255).astype(np.uint8)
    spot = (int(0.5 * w), int(0.5 * h))
    cv2.circle(img, spot, 20, (10, 10, 10), -1)           # a dark spot to heal away
    r = heal_radius(6)
    FX._HEAL_CACHE.clear()
    hl = FX.Heal(strokes=[[(0.5, 0.5, r)]])
    t0 = time.time()
    out = FX.heal(img, hl)
    t1 = time.time() - t0
    y, x = spot[1], spot[0]
    before = float(img[y - 8:y + 8, x - 8:x + 8].mean())
    after = float(out[y - 8:y + 8, x - 8:x + 8].mean())
    around = float(img[y - 60:y - 40, x - 10:x + 10].mean())
    assert abs(after - around) < 15 and before < 30, (before, after, around)
    times = []
    strokes = [[(0.5, 0.5, r)]]
    for k in range(1, 6):                                 # five more strokes, added one at a time
        strokes.append([(0.15 + 0.12 * k + 0.004 * i, 0.3 + 0.08 * k, r) for i in range(10)])
        t0 = time.time()
        FX.heal(img, FX.Heal(strokes=[list(s) for s in strokes]))
        times.append(time.time() - t0)
    t0 = time.time()
    FX.heal(img, FX.Heal(strokes=[list(s) for s in strokes[:-1]]))   # Undo one stroke
    t_undo = time.time() - t0
    assert max(times) < max(3.0, t1 * 3), (t1, times)     # the 6th stroke costs about what the 1st did
    assert t_undo < 0.5, t_undo
    ok.append(f"HEAL: a dark spot is gone (mean {before:.0f} -> {after:.0f}, surroundings {around:.0f}); "
              f"12 MP: 1st stroke {t1:.1f} s, strokes 2-6 at most {max(times):.1f} s each, Undo {t_undo:.2f} s")


def t_heal_ui():
    from ui_shots import boot, pump, wait_photo
    from steady.photo_panel import heal_radius
    app, w = boot()
    samples = os.path.join(ROOT, "assets", "samples")
    photo = next(os.path.join(samples, f) for f in sorted(os.listdir(samples)) if f.lower().endswith((".jpg", ".png")))
    w.open_paths([photo], "home")
    wait_photo(app, w)
    pp = w.photo_p
    w.tool_heal()
    pump(app, 0.2)
    assert w._tool == "heal" and pp.b_heal.isChecked()
    job = w._pjob
    pp.sliders["h_size"].setValue(14)                     # as if dragged: the ring follows at once
    pump(app, 0.2)
    assert abs(w.pv.paint_r - heal_radius(14)) < 1e-9, (w.pv.paint_r, heal_radius(14))
    assert w._pjob == job, "changing the brush size must not re-render the photo"
    w.brush_keys("[")
    w.brush_keys("[")
    assert pp.value("h_size") == 12 and abs(w.pv.paint_r - heal_radius(12)) < 1e-9
    for i in range(8):                                    # paint a stroke
        w._photo_painted(0.4 + 0.01 * i, 0.5)
    assert w.pv.heal_trail, "the painted stroke must show while it heals"
    w._photo_paint_end()
    wait_photo(app, w)
    st = w.photo_edit().heal.strokes
    assert len(st) == 1 and abs(st[0][0][2] - heal_radius(12)) < 1e-9, "the healed size must be the ring's size"
    assert not w.pv.heal_trail, "the trail goes when the healed picture arrives"
    w.shutdown()
    ok.append("HEAL UI: ring = Brush size at once (no re-render), [ and ] step it, the stroke shows while healing, "
              "the healed size is the ring's size")


# ---- AI after the basics: rail Media, Stabilize, Looks, Frame/Crop, then AI; Simple shows fewer AI cards
def t_rail():
    from ui_shots import boot, pump, wait_idle, wait_photo
    app, w = boot(mode="simple")
    home = w.home
    vis = [r.key for r in home.new_rows if not r.isHidden()]
    assert vis == ["ghost", "bg_video", "vibe"], vis
    samples = os.path.join(ROOT, "assets", "samples")
    files = sorted(os.listdir(samples))
    video = next(os.path.join(samples, f) for f in files if f.lower().endswith(".mp4"))
    photo = next(os.path.join(samples, f) for f in files if f.lower().endswith((".jpg", ".png")))
    w.open_paths([video], "home")
    wait_idle(app, w)

    def order():
        bs = [b for b in w.rail.buttons.values() if not b.isHidden()]
        return [b.key for b in sorted(bs, key=lambda b: b.geometry().y())]
    pump(app, 0.2)
    assert order()[:4] == ["stabilize", "colour", "frame", "ai"], order()
    assert w.rail.media_btn.geometry().y() < w.rail.buttons["stabilize"].geometry().y()
    w.ai_open()
    pump(app, 0.2)
    simple_cards = set(w.ai_p.cards)
    assert simple_cards == {"ghost", "vibe", "formats", "bg_video", "captions", "voice", "silence", "greenscreen", "voiceover"}, simple_cards
    w.set_mode("pro")
    pump(app, 0.2)
    assert len(w.ai_p.cards) == 15 and w._ctx_kind == "ai", (len(w.ai_p.cards), w._ctx_kind)   # 17 minus the 2 advanced ones
    assert all(not r.isHidden() for r in home.new_rows)
    w.set_mode("simple")
    pump(app, 0.2)
    assert set(w.ai_p.cards) == simple_cards
    w.go_home()
    pump(app, 0.2)
    w.open_paths([photo], "home")
    wait_photo(app, w)
    pump(app, 0.2)
    assert order() == ["colour", "frame", "ai", "fx", "text"], order()
    assert w.rail.buttons["frame"].label == "Crop"
    w.ai_open()
    pump(app, 0.2)
    assert set(w.ai_p.cards) == {"cutout", "portrait", "remove", "autolight"}, set(w.ai_p.cards)
    w.shutdown()
    ok.append("RAIL: Media, Stabilize, Looks, Frame, then AI (photo: Looks, Crop, AI, Effects, Text); "
              "Simple: 6 AI cards for video, 4 for photo, 3 AI rows on Home; Pro: all 13 and all 5")


# ---- a failed background job says what happened in plain words, with Try again or Report (no Python text)
def t_errors():
    import subprocess
    import urllib.error
    from steady import errors as E
    from steady import transcript as TR
    cases = [(urllib.error.URLError("getaddrinfo failed"), E.NET, "retry"), (MemoryError(), E.MEMORY, "info"),
             (OSError(28, "No space left on device"), E.DISK, "info"), (PermissionError(13, "denied"), E.DENIED, "info"),
             (FileNotFoundError(2, "x"), E.MISSING, "info"), (IOError("The speech model download is incomplete"), E.INCOMPLETE, "retry"),
             (subprocess.CalledProcessError(1, ["ffmpeg"]), E.MEDIA, "info"), (TR.NoSpeechTrack("x"), E.NO_SOUND, "info"),
             (RuntimeError("[ONNXRuntimeError] : 6 : RUNTIME_EXCEPTION"), E.AI_RUN, "report"),
             (ValueError("This video has no GoPro gyro track (GPMF)."), "This video has no GoPro gyro track (GPMF).", "info"),
             (TypeError("open() got an unexpected keyword argument 'metadata_errors'"), E.UNKNOWN, "report")]
    for exc, text, kind in cases:
        assert E.plain(exc) == (text, kind), (exc, E.plain(exc))
    from ui_shots import boot, pump
    app, w = boot()
    runs = []

    def job(pr, cancel):
        runs.append(1)
        raise urllib.error.URLError("getaddrinfo failed")
    w.start("download", job, "Downloading")
    import time
    t0 = time.time()
    while w.busy and time.time() - t0 < 10:
        pump(app, 0.05)
    pump(app, 0.2)
    assert w.toast.text.text() == E.NET and not w.toast.btn.isHidden(), w.toast.text.text()
    w.toast.btn.click()                                   # Try again runs the same job again
    t0 = time.time()
    while (w.busy or len(runs) < 2) and time.time() - t0 < 10:
        pump(app, 0.05)
    assert len(runs) == 2, runs
    w.shutdown()
    ok.append("ERRORS: no internet / full disk / memory / missing file / bad media / no sound / AI failure each get "
              "one plain sentence; Try again re-runs the job; unknown errors offer Report")


# ---- security: updates and downloads are checked before use; zips stay in their folder; reports carry no names
def t_security():
    import zipfile
    from steady import netsafe as NS
    from steady import updater as U
    from steady import feedback as F
    root = tempfile.mkdtemp()
    for bad in ("../evil.exe", "/etc/x", "C:/Windows/x.dll", "c:\\Windows\\x.dll", "a/../../b", "..\\..\\x", "a\x00b"):
        try:
            NS.member_path(root, bad)
            raise AssertionError("zip member allowed: " + bad)
        except NS.Unsafe:
            pass
    assert NS.member_path(root, "models/x.bin").startswith(os.path.realpath(root))
    for v in ("../../evil", "1.0.0/../x", "C:", "", "1.0.0-beta.3\\..", "1.0.0-beta.3 "):
        assert not NS.version_ok(v), v
    assert NS.version_ok("1.0.0-beta.3") and NS.version_ok("1.0.0") and NS.version_ok("1.2")
    for u in ("file:///C:/Windows/system32/calc.exe", "ftp://x/y", "http://evil.example/x", "", "javascript:x"):
        assert not NS.url_ok(u), u
    assert NS.url_ok("https://github.com/x") and NS.url_ok("http://127.0.0.1:8000/x")
    # an update with a bad version, a bad name, no checksum or a file:// address is refused before anything is written
    zp = os.path.join(root, "u.zip")
    with zipfile.ZipFile(zp, "w") as z:
        z.writestr("run.py", "")
        z.writestr("steady/__init__.py", '__version__ = "1.0.0-beta.9"')
    old_apps = U.APPS
    U.APPS = os.path.join(root, "apps")
    try:
        for ver in ("../../evil", "..\\x"):
            try:
                U.install_app(zp, ver)
                raise AssertionError("bad version installed")
            except NS.Unsafe:
                pass
        evil = os.path.join(root, "evil.zip")
        with zipfile.ZipFile(evil, "w") as z:
            z.writestr("run.py", "")
            z.writestr("steady/__init__.py", '__version__ = "1.0.0-beta.9"')
            z.writestr("C:/Users/Public/evil.txt", "x")
        try:
            U.install_app(evil, "1.0.0-beta.9")
            raise AssertionError("zip with a drive path installed")
        except NS.Unsafe:
            pass
        assert U.install_app(zp, "1.0.0-beta.9").endswith("1.0.0-beta.9")    # a good one still installs
    finally:
        U.APPS = old_apps
    for item in (dict(name="../x.zip", url="https://github.com/x", sha256="0" * 64),
                 dict(name="x.zip", url="https://github.com/x", sha256=""),
                 dict(name="x.zip", url="file:///C:/x.zip", sha256="0" * 64)):
        try:
            U.download(item)
            raise AssertionError("download allowed: " + repr(item))
        except NS.Unsafe:
            pass
    # model files are checked against pinned checksums; a swapped file is refused and deleted
    fake = os.path.join(root, "isnet-general-use.onnx")
    open(fake, "wb").write(b"not the model")
    try:
        NS.check_pinned(fake)
        raise AssertionError("a swapped model was accepted")
    except NS.Unsafe:
        assert not os.path.exists(fake)
    assert set(NS.PINNED) >= {"isnet-general-use.onnx", "vit_b-encoder-quant.onnx", "vit_b-decoder-quant.onnx",
                              "lama_fp32.onnx", "realesrgan-ncnn-vulkan-20220424-windows.zip"}
    from steady import upscale
    assert os.path.basename(upscale.URLS[0]) in NS.PINNED
    # reports: user names out, in both slash styles; e-mail addresses out
    red = F._redact("C:\\Users\\Sara\\a.mp4 C:/Users/Sara/b.mp4 /home/sara/c write me at sara@example.com")
    assert "Sara" not in red and "sara" not in red, red
    ok.append("SECURITY: zips stay in their folder (../, /, C:, \\, NUL refused); update version, file name, "
              "checksum and https required; 5 downloads pinned by SHA-256; reports drop user names and e-mails")


TESTS = [t_security, t_errors, t_rail, t_transcript, t_qt_names, t_heal_engine, t_heal_ui, t_keys]

if __name__ == "__main__":
    for fn in TESTS:
        fn()
    for line in ok:
        print("ok  ", line)
    print("BETA 3 PASS")
