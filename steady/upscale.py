"""Offline AI upscaling (Real-ESRGAN), three backends in order of preference:

  1. BUNDLED ONNX models (assets/models/realesr-*.onnx, converted by tools/make_esrgan_onnx.py from the official
     weights). Runs through onnxruntime: DirectML on any Windows GPU, else CPU. Nothing to download - works everywhere.
  2. pip package `realesrgan-ncnn-py` (x4plus, heavier network) when it is installed (Python 3.11/3.12 wheels only).
  3. the official standalone `realesrgan-ncnn-vulkan.exe` if the user downloaded it (needs a Vulkan driver).
"""
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

import cv2
import numpy as np

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets")
ONNX = {"photo": "realesr-general-x4v3.onnx", "animation": "realesr-animevideov3.onnx"}
ENGINES = {"photo": 4, "animation": 3}                       # pip package model ids
EXE_MODELS = {"photo": "realesrgan-x4plus", "animation": "realesrgan-x4plus-anime"}
URLS = ["https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/realesrgan-ncnn-vulkan-20220424-windows.zip"]
MIN_BYTES = 40_000_000
_NOWIN = 0x08000000 if os.name == "nt" else 0
TILE, PAD = 512, 16


# ---------------------------------------------------------------- backend 1: bundled ONNX
def onnx_path(engine="photo"):
    p = os.path.join(ASSETS, "models", ONNX.get(engine, ONNX["photo"]))
    return p if os.path.isfile(p) else None


def onnx_ready():
    try:
        import onnxruntime  # noqa
    except Exception:
        return False
    return onnx_path("photo") is not None


class _OnnxRunner:
    def __init__(self, engine, device):
        import onnxruntime as ort
        avail = ort.get_available_providers()
        prov = ["CPUExecutionProvider"]
        if device != "cpu":
            if "DmlExecutionProvider" in avail:
                prov = ["DmlExecutionProvider", "CPUExecutionProvider"]
            elif "CUDAExecutionProvider" in avail:
                prov = ["CUDAExecutionProvider", "CPUExecutionProvider"]
            elif "CoreMLExecutionProvider" in avail:                  # Apple silicon / macOS
                prov = ["CoreMLExecutionProvider", "CPUExecutionProvider"]
        so = ort.SessionOptions()
        so.log_severity_level = 3
        self.s = ort.InferenceSession(onnx_path(engine), so, providers=prov)
        self.provider = self.s.get_providers()[0]
        self.inp = self.s.get_inputs()[0].name

    def _run(self, bgr):
        x = bgr[:, :, ::-1].astype(np.float32).transpose(2, 0, 1)[None] / 255.0
        y = self.s.run(None, {self.inp: np.ascontiguousarray(x)})[0][0]
        return (np.clip(y.transpose(1, 2, 0), 0, 1) * 255 + 0.5).astype(np.uint8)[:, :, ::-1]

    def process_cv2(self, bgr):
        h, w = bgr.shape[:2]
        if h <= TILE and w <= TILE:
            return self._run(bgr)
        out = np.zeros((h * 4, w * 4, 3), np.uint8)                     # tiles with overlap, seams cropped away
        for y0 in range(0, h, TILE):
            for x0 in range(0, w, TILE):
                y1, x1 = min(h, y0 + TILE), min(w, x0 + TILE)
                py0, px0, py1, px1 = max(0, y0 - PAD), max(0, x0 - PAD), min(h, y1 + PAD), min(w, x1 + PAD)
                t = self._run(bgr[py0:py1, px0:px1])
                out[y0 * 4:y1 * 4, x0 * 4:x1 * 4] = t[(y0 - py0) * 4:(y1 - py0) * 4, (x0 - px0) * 4:(x1 - px0) * 4]
        return out


# ---------------------------------------------------------------- backend 2: pip package
def _import():
    try:
        import realesrgan_ncnn_py as m
        return m
    except Exception:
        try:
            import importlib.util
            spec = importlib.util.find_spec("realesrgan_ncnn_py")
            if spec and spec.submodule_search_locations:
                sys.path.insert(0, list(spec.submodule_search_locations)[0])
                import realesrgan_ncnn_vulkan as m
                return m
        except Exception:
            pass
    return None


# ---------------------------------------------------------------- backend 3: standalone exe
def exe_dir():
    base = os.environ.get("LOCALAPPDATA")
    d = os.path.join(base, "Steady", "realesrgan") if base else os.path.join(os.path.expanduser("~"), ".steady", "realesrgan")
    os.makedirs(d, exist_ok=True)
    return d


def exe_path():
    name = "realesrgan-ncnn-vulkan.exe" if os.name == "nt" else "realesrgan-ncnn-vulkan"
    for p in (os.environ.get("STEADY_REALESRGAN"), os.path.join(exe_dir(), name)):
        if p and os.path.isfile(p):
            return p
    return None


def exe_ready():
    p = exe_path()
    return bool(p) and os.path.isfile(os.path.join(os.path.dirname(p), "models", "realesrgan-x4plus.bin"))


def download_exe(progress=None, cancel=None):
    """Optional: the heavier x4plus network as the official standalone program (~45 MB, once)."""
    d = exe_dir()
    zp = os.path.join(d, "download.zip")
    last = None
    for url in URLS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Steady"})
            with urllib.request.urlopen(req, timeout=30) as r, open(zp, "wb") as f:
                total = int(r.headers.get("Content-Length") or 0)
                got = 0
                while True:
                    if cancel is not None and cancel():
                        raise RuntimeError("cancelled")
                    b = r.read(1 << 20)
                    if not b:
                        break
                    f.write(b)
                    got += len(b)
                    if progress and total:
                        progress(min(0.95, got / total * 0.95))
            if os.path.getsize(zp) < MIN_BYTES:
                raise RuntimeError("download was incomplete")
            from . import netsafe                         # this zip holds a program Steady runs: check it exactly
            netsafe.check_pinned(zp, os.path.basename(url))
            break
        except Exception as e:      # noqa
            last = e
    else:
        raise RuntimeError(f"Could not download ({last}). Check your internet connection, or download {URLS[0]} yourself and unzip it into {d}")
    from . import netsafe
    with zipfile.ZipFile(zp) as z:
        for n in z.namelist():
            if n.endswith("/") or n.lower().endswith((".jpg", ".mp4", ".md")):
                continue
            dst = netsafe.member_path(d, n)               # never outside the upscaler's folder
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with z.open(n) as s, open(dst, "wb") as o:
                shutil.copyfileobj(s, o)
    try:
        os.remove(zp)
    except OSError:
        pass
    if not exe_ready():
        raise RuntimeError("The download unpacked incorrectly. Delete the folder " + d + " and try again.")
    if os.name != "nt":
        os.chmod(exe_path(), 0o755)
    if progress:
        progress(1.0)
    return exe_path()


class _ExeRunner:
    def __init__(self, engine, gpu):
        self.exe, self.model, self.gpu = exe_path(), EXE_MODELS.get(engine, "realesrgan-x4plus"), gpu
        self.tmp = tempfile.mkdtemp(prefix="steady_esr_")
        self.src, self.dst = os.path.join(self.tmp, "i.png"), os.path.join(self.tmp, "o.png")

    def _run(self, gpu):
        cmd = [self.exe, "-i", self.src, "-o", self.dst, "-n", self.model, "-s", "4", "-f", "png", "-m",
               os.path.join(os.path.dirname(self.exe), "models"), "-g", str(gpu)]
        return subprocess.run(cmd, capture_output=True, text=True, creationflags=_NOWIN, cwd=os.path.dirname(self.exe))

    def process_cv2(self, bgr):
        cv2.imwrite(self.src, bgr)
        r = self._run(self.gpu)
        if (r.returncode != 0 or not os.path.isfile(self.dst)) and self.gpu >= 0:
            self.gpu = -1
            r = self._run(-1)
        out = cv2.imread(self.dst) if os.path.isfile(self.dst) else None
        if r.returncode != 0 or out is None:
            raise RuntimeError("AI upscaler failed (needs a Vulkan-capable graphics driver): " + (r.stderr or r.stdout or "no output").strip()[-300:])
        os.remove(self.dst)
        return out

    def __del__(self):
        shutil.rmtree(getattr(self, "tmp", ""), ignore_errors=True)


# ---------------------------------------------------------------- public
def available() -> bool:
    return onnx_ready() or _import() is not None or exe_ready()


def can_download() -> bool:
    """The optional heavier x4plus network can be fetched (Windows only, not yet present)."""
    return os.name == "nt" and _import() is None and not exe_ready()


def backend_name() -> str:
    if onnx_ready():
        return "built-in (ONNX)"
    if _import() is not None:
        return "ncnn package"
    if exe_ready():
        return "ncnn program"
    return "none"


class Upscaler:
    """factor: 1.5 or 2 (or 3/4).  engine: 'photo' | 'animation'.  device: 'auto' | 'cpu' | GPU index.
    quality: 'fast' = bundled compact network, 'best' = x4plus if the ncnn package/program is present."""

    def __init__(self, factor=2.0, engine="photo", device="auto", quality="fast"):
        order = [-1] if device == "cpu" else ([int(device)] if str(device).isdigit() else [0, -1])
        self.r, self.gpu, err = None, order[0], None
        want_best = quality == "best"
        m = _import()
        if want_best and m is not None:
            cls, model = getattr(m, "Realesrgan"), ENGINES.get(engine, 4)
            for gid in order:
                try:
                    self.r, self.gpu = cls(gpuid=gid, model=model), gid
                    break
                except Exception as e:      # noqa
                    err = e
        if self.r is None and want_best and exe_ready():
            self.r = _ExeRunner(engine, order[0])
        if self.r is None and onnx_ready():
            try:
                self.r = _OnnxRunner(engine, device)
                self.provider = self.r.provider
            except Exception as e:      # noqa
                err = e
        if self.r is None and m is not None:            # fall back to any backend that exists
            try:
                self.r = getattr(m, "Realesrgan")(gpuid=order[0], model=ENGINES.get(engine, 4))
            except Exception as e:      # noqa
                err = e
        if self.r is None and exe_ready():
            self.r = _ExeRunner(engine, order[0])
        if self.r is None:
            raise RuntimeError("The AI upscaler could not start" + (f": {err}" if err else " (assets/models is missing)."))
        self.factor = float(factor)

    def __call__(self, bgr: np.ndarray) -> np.ndarray:
        h, w = bgr.shape[:2]
        big = self.r.process_cv2(bgr)                                     # x4 with the neural net
        tw, th = self.out_size(w, h)
        if (tw, th) == (big.shape[1], big.shape[0]):
            return big
        return cv2.resize(big, (tw, th), interpolation=cv2.INTER_AREA)    # downscale = extra anti-aliasing

    def out_size(self, w, h):
        return int(round(w * self.factor / 2) * 2), int(round(h * self.factor / 2) * 2)
