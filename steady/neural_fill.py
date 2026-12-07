"""Neural edge fill: LaMa (large-mask inpainting, ONNX) paints the border area that NO neighbouring frame could cover.
Runs on the GPU through DirectML (any Windows GPU) / CUDA, else CPU. The model (~200 MB) downloads once, then works offline.
Only the leftover holes go through the network (the classical temporal fill handles everything else), which keeps it fast
and keeps most pixels real."""
import os
import sys
import urllib.request

import cv2
import numpy as np

URLS = [  # the same file (Carve's unmodified export of big-LaMa, Apache-2.0), GitHub first - it is reachable from more networks
    "https://github.com/sounak1125/RefBoard/releases/download/inpaint-model-v1/lama_fp32.onnx",
    "https://huggingface.co/Carve/LaMa-ONNX/resolve/main/lama_fp32.onnx",
]
MIN_BYTES = 90_000_000      # the installers ship LaMa with float16-stored weights (~106 MB); downloads are ~208 MB


def model_dir():
    """Per-user folder for downloaded models: %LOCALAPPDATA%\\Steady\\models on Windows,
    ~/Library/Application Support/Steady/models on macOS, ~/.steady/models elsewhere."""
    import sys
    if os.environ.get("LOCALAPPDATA"):
        d = os.path.join(os.environ["LOCALAPPDATA"], "Steady", "models")
    elif sys.platform == "darwin":
        d = os.path.join(os.path.expanduser("~"), "Library", "Application Support", "Steady", "models")
    else:
        d = os.path.join(os.path.expanduser("~"), ".steady", "models")
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        pass
    return d


BUNDLED = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "models", "lama", "lama_fp32.onnx")


def model_path():
    """The installer ships LaMa inside the app (assets/models/lama); a downloaded copy works too."""
    if os.environ.get("STEADY_INPAINT_MODEL"):
        return os.environ["STEADY_INPAINT_MODEL"]
    if os.path.isfile(BUNDLED):
        return BUNDLED
    return os.path.join(model_dir(), "lama_fp32.onnx")


def runtime_available():
    try:
        import onnxruntime  # noqa
        return True
    except Exception:
        return False


def available():
    p = model_path()
    return runtime_available() and os.path.isfile(p) and (os.path.getsize(p) > MIN_BYTES or os.environ.get("STEADY_INPAINT_MODEL"))


def download(progress=None, cancel=None):
    """First-run download of the model (needs internet once)."""
    dst = model_path()
    err = None
    for url in URLS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Steady"})
            with urllib.request.urlopen(req, timeout=30) as r, open(dst + ".part", "wb") as f:
                total, got = int(r.headers.get("Content-Length", 0)), 0
                while True:
                    if cancel and cancel():
                        raise InterruptedError
                    b = r.read(1 << 20)
                    if not b:
                        break
                    f.write(b)
                    got += len(b)
                    if progress and total:
                        progress(got / total)
            if os.path.getsize(dst + ".part") < MIN_BYTES:
                raise IOError("downloaded file is too small")
            from . import netsafe
            netsafe.check_pinned(dst + ".part", "lama_fp32.onnx")
            os.replace(dst + ".part", dst)
            return dst
        except InterruptedError:
            raise
        except Exception as e:      # noqa
            err = e
    raise RuntimeError(f"Could not download the AI fill model: {err}")


class NeuralFill:
    SIZE = 512

    def __init__(self, path=None):
        import onnxruntime as ort
        path = path or model_path()
        prov = [p for p in ("DmlExecutionProvider", "CUDAExecutionProvider", "CoreMLExecutionProvider")
                if p in ort.get_available_providers()] + ["CPUExecutionProvider"]
        so = ort.SessionOptions()
        so.enable_cpu_mem_arena = False                  # give LaMa's working memory back after each fill
        self.sess = ort.InferenceSession(path, so, providers=prov)
        ins = self.sess.get_inputs()
        self.names = (ins[0].name, ins[1].name)
        shp = ins[0].shape
        self.size = int(shp[-1]) if isinstance(shp[-1], int) else self.SIZE
        self.provider = self.sess.get_providers()[0]

    def __call__(self, bgr, hole, context=48):
        """Fill `hole` (bool HxW) in a BGR frame. Only a crop around the hole is processed."""
        h, w = hole.shape
        ys, xs = np.nonzero(hole)
        if len(xs) == 0:
            return bgr
        x0, x1, y0, y1 = max(0, xs.min() - context), min(w, xs.max() + 1 + context), max(0, ys.min() - context), min(h, ys.max() + 1 + context)
        side = max(x1 - x0, y1 - y0, 64)                          # square crop so nothing is stretched
        cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
        sx0, sy0 = int(min(max(0, cx - side // 2), max(0, w - side))), int(min(max(0, cy - side // 2), max(0, h - side)))
        crop = bgr[sy0:sy0 + side, sx0:sx0 + side]
        m = hole[sy0:sy0 + side, sx0:sx0 + side]
        ch, cw = crop.shape[:2]
        S = self.size
        img = cv2.resize(cv2.cvtColor(crop, cv2.COLOR_BGR2RGB), (S, S), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
        msk = cv2.resize(m.astype(np.uint8), (S, S), interpolation=cv2.INTER_NEAREST).astype(np.float32)
        msk = cv2.dilate(msk, np.ones((5, 5), np.float32))
        out = self.sess.run(None, {self.names[0]: img.transpose(2, 0, 1)[None], self.names[1]: msk[None, None]})[0][0]
        out = out.transpose(1, 2, 0)
        if out.max() <= 2.0:                                      # model returned 0..1
            out = out * 255.0
        out = cv2.cvtColor(np.clip(out, 0, 255).astype(np.uint8), cv2.COLOR_RGB2BGR)
        out = cv2.resize(out, (cw, ch), interpolation=cv2.INTER_CUBIC)
        alpha = cv2.GaussianBlur(cv2.dilate(m.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(np.float32), (0, 0), 2.5)[..., None]
        alpha = np.maximum(alpha, m[..., None].astype(np.float32))
        res = bgr.copy()
        res[sy0:sy0 + ch, sx0:sx0 + cw] = np.clip(alpha * out + (1 - alpha) * crop, 0, 255).astype(np.uint8)
        return res


_engine = None


_get_lock = __import__("threading").Lock()


def get():
    """Shared engine or None (no runtime / model yet). One engine even when two threads ask at once."""
    global _engine
    with _get_lock:
        if _engine is None and available():
            try:
                _engine = NeuralFill()
            except Exception:
                return None
        return _engine
