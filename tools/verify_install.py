"""Check an installed Steady end to end, the way a tester would, without touching any real files.

    <install folder>\\runtime\\python.exe <install folder>\\app\\tools\\verify_install.py

It makes a short test video with sound, a photo and a WAV in a temporary folder (with Steady's own FFmpeg), then,
in the real app (window hidden):
  1. opens the video, turns stabilization on, exports an MP4, checks it has picture AND sound, and reopens it;
  2. opens the photo, saves it through the photo pipeline and reopens the result;
  3. opens the WAV in the Audio studio, applies a fade, exports a WAV and reopens it.
Prints one line per check and ends with VERIFY PASS (exit code 0) or VERIFY FAIL (exit code 1)."""
import faulthandler
import os
import subprocess
import sys
import tempfile
import time
import traceback

faulthandler.enable(all_threads=True)       # a native crash (segfault) prints where every thread was, not just "139"

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("ok    " if ok else "FAIL  ") + name + (f"   ({detail})" if detail else ""), flush=True)


def pump(app, s):
    t = time.time()
    while time.time() - t < s:
        app.processEvents()
        time.sleep(0.01)


def wait(app, w, limit=600):
    t = time.time()
    pump(app, 0.3)
    while (w.busy or getattr(w, "_then", None)) and time.time() - t < limit:
        pump(app, 0.2)
    pump(app, 0.5)


def streams(ff, path):
    r = subprocess.run([ff, "-hide_banner", "-i", path], capture_output=True, text=True, creationflags=NOWIN)
    err = r.stderr
    return ("Video:" in err), ("Audio:" in err)


def main():
    from steady import __version__, version_label
    print(f"Steady {version_label()} ({__version__}) from {ROOT}", flush=True)
    import imageio_ffmpeg
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    tmp = tempfile.mkdtemp(prefix="steady_verify_")
    vid, pic, wav = (os.path.join(tmp, n) for n in ("test clip.mp4", "test photo.jpg", "test sound.wav"))
    subprocess.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=4",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=4", "-vf", "rotate=0.02*sin(9*t)",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", vid], check=True, creationflags=NOWIN)
    subprocess.run([ff, "-v", "error", "-y", "-i", vid, "-frames:v", "1", "-q:v", "2", pic], check=True, creationflags=NOWIN)
    subprocess.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=330:duration=3", "-ac", "2", wav],
                   check=True, creationflags=NOWIN)
    check("test media made", all(os.path.isfile(p) for p in (vid, pic, wav)), tmp)

    from PySide6.QtWidgets import QApplication, QDialog, QFileDialog
    app = QApplication.instance() or QApplication([])
    from steady import i18n
    from steady import theme as T
    from steady.app import Main
    from steady.settings import Store
    T.load_fonts()
    app.setStyleSheet(T.qss())
    i18n.load("en")
    st = Store()
    st.set("first_run", False)
    w = Main(st)
    w.resize(1366, 768)
    w.show()
    pump(app, 1.0)

    # 1. video with sound -> MP4 -> reopen
    out_mp4 = os.path.join(tmp, "exported.mp4")
    w.open_paths([vid], "home")
    wait(app, w)
    check("video opens in the editor", bool(w.project.clusters) and w.stack.currentIndex() == 1)
    w.stab_on.setChecked(True)
    wait(app, w)
    w.cl.settings = w.capture()
    w.run_export(out_mp4, [])
    wait(app, w, 900)
    v, a = streams(ff, out_mp4) if os.path.isfile(out_mp4) else (False, False)
    check("MP4 exported with picture and sound", v and a, f"{os.path.getsize(out_mp4) // 1024} KB" if os.path.isfile(out_mp4) else "no file")
    from steady import audio_fx as A
    import numpy as np
    snd = A.load(out_mp4) if a else np.zeros((0, 2))
    rms = float(np.sqrt(np.mean(snd ** 2))) if len(snd) else 0.0
    check("the exported sound is not silent", rms > 0.01, f"rms {rms:.3f}, {len(snd) / A.SR:.1f} s")
    w.open_paths([out_mp4], "home")
    wait(app, w)
    check("the exported MP4 reopens", bool(w.project.clusters) and w.project.clusters[0].take.path == out_mp4
          and w.st is not None and w.st.n > 0, f"{w.st.n if w.st else 0} frames")

    # 2. photo -> save -> reopen
    out_jpg = os.path.join(tmp, "photo saved.jpg")
    w.open_paths([pic], "home")
    wait(app, w)
    check("photo opens", w.is_photo())
    from steady import photo_export as PE

    def _accept(self):
        self.out = out_jpg
        return QDialog.Accepted
    PE.PhotoExportDialog.exec = _accept
    w.export_photo()
    wait(app, w)
    from steady.stills import read_image
    ok = os.path.isfile(out_jpg)
    img = read_image(out_jpg) if ok else None
    check("photo saved", ok and img is not None and img.shape[1] >= 1000, f"{img.shape[1]}x{img.shape[0]}" if img is not None else "no file")
    w.open_paths([out_jpg], "home")
    wait(app, w)
    check("the saved photo reopens", w.is_photo() and getattr(w.cl.take, "photo", "") == out_jpg)

    # 3. WAV -> Audio studio -> export -> reopen
    print("..    opening the WAV in the Audio studio", flush=True)
    out_wav = os.path.join(tmp, "sound exported.wav")
    w.open_paths([wav], "home")
    pump(app, 2.0)
    s = w.audio_studio
    check("WAV opens in the Audio studio", w.stack.currentIndex() == 2 and s.buf is not None, f"{len(s.buf) / A.SR:.1f} s" if s.buf is not None else "")
    s.fade_in()
    QFileDialog.getSaveFileName = staticmethod(lambda *a_, **k: (out_wav, "WAV (*.wav)"))
    s.export()
    back = A.load(out_wav) if os.path.isfile(out_wav) else np.zeros((0, 2))
    check("WAV exported", len(back) > A.SR * 2.5, f"{len(back) / A.SR:.2f} s")
    w.open_paths([out_wav], "home")
    pump(app, 2.0)
    check("the exported WAV reopens", s.buf is not None and abs(len(s.buf) - len(back)) < A.SR * 0.05)
    w.shutdown()
    print("files kept for a look:", tmp)
    passed = all(results)
    print("VERIFY PASS" if passed else "VERIFY FAIL", flush=True)
    return 0 if passed else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:                                     # noqa
        traceback.print_exc()
        print("VERIFY FAIL", flush=True)
        sys.exit(1)
