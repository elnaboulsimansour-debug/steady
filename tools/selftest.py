"""Steady self-test: checks THIS computer end to end and writes selftest_report.txt (send it to me if anything fails).
   python tools/selftest.py            (or double-click Steady-SelfTest.bat)"""
import faulthandler, importlib, os, platform, subprocess, sys, tempfile, time, traceback

faulthandler.enable(all_threads=True)       # a native crash prints where it happened
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
LINES, FAILS = [], []


def check(name, fn, required=True):
    t = time.time()
    try:
        info = fn()
        LINES.append(f"PASS  {name}" + (f"  -  {info}" if info else "") + f"  ({time.time() - t:.1f}s)")
    except Exception as e:      # noqa
        LINES.append(f"{'FAIL' if required else 'WARN'}  {name}  -  {type(e).__name__}: {e}")
        if required:
            FAILS.append(name)
            LINES.append("      " + traceback.format_exc().strip().replace("\n", "\n      ")[-900:])


def main():
    LINES.append(f"Steady self-test  |  {platform.platform()}  |  Python {sys.version.split()[0]}  |  {time.strftime('%Y-%m-%d %H:%M')}")
    for m in ("cv2", "numpy", "scipy", "yaml", "imageio_ffmpeg"):
        check(f"import {m}", lambda m=m: getattr(importlib.import_module(m), "__version__", "ok"))
    check("import PySide6 (Qt)", lambda: __import__("PySide6").__version__)
    # (no Qt Multimedia check: Steady never uses it - the tour draws itself - and Setup ships PySide6-Essentials,
    #  which leaves it out on purpose)
    from steady.core import ffmpeg_path, detect_encoder, Stabilizer
    check("FFmpeg found", lambda: ffmpeg_path() or (_ for _ in ()).throw(RuntimeError("no ffmpeg")))
    check("hardware encoder detection", lambda: detect_encoder(ffmpeg_path()))
    def _upscale_runs():
        """Actually push a frame through the neural network - 'installed' is not the same as 'works'."""
        import numpy as np
        from steady import upscale as U
        if not U.available():
            raise RuntimeError("no backend (assets/models missing?)")
        up = U.Upscaler(2.0, "photo", "auto")
        out = up(np.random.default_rng(0).integers(0, 255, (72, 128, 3), dtype=np.uint8))
        if out.shape[:2] != (144, 256):
            raise RuntimeError(f"wrong output size {out.shape}")
        return f"{U.backend_name()}, {getattr(up, 'provider', 'n/a')}, 128x72 -> 256x144"
    check("AI upscaler runs a frame", _upscale_runs, False)
    check("colour grading + masks", lambda: (__import__("steady.grade", fromlist=["x"]),
                                             f"{len(__import__('steady.grade', fromlist=['x']).PRESET_NAMES)} looks")[1])
    def _films():
        from steady import tour
        if os.path.isfile(os.path.join(ROOT, "assets", "intro.mp4")):
            raise RuntimeError("an intro film is still in assets (it was removed from the app)")
        return f"guided tour present ({len(tour.__doc__ or '')} chars of docs), no intro film"
    check("guided tour (no intro film)", _films, False)
    def _fonts():
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])      # QFontDatabase needs a running app
        from steady import theme as _T
        _T.load_fonts()
        fams = _T.families()
        return f"{len(fams)} families: {', '.join(fams[:5])}"
    check("bundled fonts", _fonts, False)
    check("ONNX Runtime (neural fill)", lambda: __import__("onnxruntime").get_available_providers(), False)
    check("faster-whisper (transcripts)", lambda: __import__("faster_whisper").__version__ if hasattr(__import__("faster_whisper"), "__version__") else "ok", False)
    d = tempfile.mkdtemp()
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    from make_demo import make_demo
    clip = os.path.join(d, "t.mp4")
    check("make a test clip", lambda: make_demo(clip, 2.0, car=True))
    st = Stabilizer(clip)
    check("analyze camera motion", lambda: st.analyze() or f"{st.n} frames")
    check("stabilize + export (H.264)", lambda: (st.plan(55, "crop"), st.export(os.path.join(d, "o.mp4")))[1] or os.path.getsize(os.path.join(d, "o.mp4")))
    def ui():
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])
        from steady import theme as T
        T.load_fonts(); app.setStyleSheet(T.qss())
        from steady.app import Main
        from steady.settings import Store
        w = Main(Store()); w.show(); app.processEvents(); w.shutdown()
        return "main window builds"
    check("main window", ui)
    open(os.path.join(ROOT, "selftest_report.txt"), "w", encoding="utf-8").write("\n".join(LINES) + "\n")
    print("\n".join(LINES))
    print("\nRESULT:", "ALL REQUIRED CHECKS PASSED" if not FAILS else f"{len(FAILS)} REQUIRED CHECK(S) FAILED: {FAILS}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
