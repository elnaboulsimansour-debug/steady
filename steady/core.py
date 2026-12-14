"""Steady core engine (offline).

make_proxy()     optional light preview copy for big (4K) footage -> smooth playback + faster analysis
analyze()        camera motion: grid features + forward/backward LK + 2-pass RANSAC
track_subject()  follow a user-drawn shape (see subject.py)
plan()           smooth the path, axes, horizon lock, subject lock, adaptive zoom
render()         warp one frame: rolling-shutter fix, crop / keep / fill edges (see fill.py)
export()         pipelined FFmpeg export, hardware encoder detect, optional AI upscale, audio copied
"""
from __future__ import annotations

import math
import os
import time
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import hashlib
from collections import OrderedDict
from dataclasses import dataclass, field

import cv2
import numpy as np

from .util import gaussian_smooth, rot_matrix as _rot_matrix, h3 as _h3
from .subject import MaskTracker, BoxTracker, smooth_track
from .fill import fill_edges

PRESETS = {"Walking": 55, "Running": 70, "Drone": 40, "Action cam": 50, "Handheld": 35, "Tripod": 90}
MODE_CROP, MODE_KEEP, MODE_FILL = "crop", "keep", "fill"
SUBJ_FOLLOW, SUBJ_CENTER = "follow", "center"
QUALITY = {"Draft": 28, "Good": 22, "High": 18, "Max": 14}
_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# --------------------------------------------------------------------------- utils
def ffmpeg_path() -> str | None:
    base = os.path.dirname(os.path.abspath(sys.argv[0]))
    for c in (os.path.join(base, "ffmpeg.exe"), os.path.join(base, "bin", "ffmpeg.exe")):
        if os.path.isfile(c):
            return c
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return shutil.which("ffmpeg")


_ENC = None


def detect_encoder(ff: str) -> str:
    """Fastest working H.264 encoder: NVIDIA, Intel, AMD, Apple (VideoToolbox), else CPU."""
    global _ENC
    if _ENC:
        return _ENC
    _ENC = "libx264"
    encs = ("h264_videotoolbox",) if sys.platform == "darwin" else ("h264_nvenc", "h264_qsv", "h264_amf")
    for enc in encs:
        try:
            r = subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.1",
                                "-frames:v", "1", "-c:v", enc, "-f", "null", "-"],
                               capture_output=True, timeout=15, creationflags=_NOWIN)
            if r.returncode == 0:
                _ENC = enc
                break
        except Exception:
            pass
    return _ENC


def _enc_args(enc: str, q: int) -> list[str]:
    if enc == "h264_nvenc":
        return ["-c:v", enc, "-preset", "p5", "-rc", "vbr", "-cq", str(q + 3), "-b:v", "0"]
    if enc == "h264_qsv":
        return ["-c:v", enc, "-global_quality", str(q + 3)]
    if enc == "h264_videotoolbox":                       # Apple: constant quality 0-100 (higher = better)
        return ["-c:v", enc, "-q:v", str(int(max(35, min(90, 100 - q * 2.3)))), "-allow_sw", "1"]
    if enc == "h264_amf":
        return ["-c:v", enc, "-quality", "quality", "-rc", "cqp", "-qp_i", str(q + 3), "-qp_p", str(q + 3)]
    # MAX quality (q<=17) earns the slow preset; ECO machines always take the fast one
    from . import perf as _perf
    preset = "veryfast" if (_perf.eco() or q > 17) else "medium"
    return ["-c:v", "libx264", "-crf", str(q), "-preset", preset]


def rs_correct(src: np.ndarray, vx: float, vy: float, k: float) -> np.ndarray:
    """Undo rolling-shutter skew: row y was exposed (y/h-0.5)*k frame-times late."""
    if abs(vx) + abs(vy) < 0.3 or k <= 0:
        return src
    h, w = src.shape[:2]
    ys = ((np.arange(h, dtype=np.float32) / h) - 0.5) * k
    mx = (np.arange(w, dtype=np.float32)[None, :] + (vx * ys)[:, None]).astype(np.float32)
    my = np.repeat((np.arange(h, dtype=np.float32) + vy * ys)[:, None], w, axis=1)
    return cv2.remap(src, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


class FrameSource:
    """Sequential-friendly frame reader with an LRU cache (and optional downscale)."""

    def __init__(self, path: str, scale: float = 1.0, cap: int = 40):
        self.cap = cv2.VideoCapture(path)
        self.pos, self.scale, self.cache, self.capn = 0, scale, OrderedDict(), cap

    def get(self, j: int):
        if j in self.cache:
            self.cache.move_to_end(j)
            return self.cache[j]
        if j < self.pos or j > self.pos + 30:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, j)
            self.pos = j
        while self.pos <= j:
            ok, f = self.cap.read()
            if not ok:
                return None
            if self.scale != 1.0:
                f = cv2.resize(f, None, fx=self.scale, fy=self.scale, interpolation=cv2.INTER_AREA)
            self.cache[self.pos] = f
            if len(self.cache) > self.capn:
                self.cache.popitem(last=False)
            self.pos += 1
        return self.cache.get(j)

    def close(self):
        self.cap.release()


def _wp(img, M, size, flags=cv2.INTER_LINEAR, border=cv2.BORDER_CONSTANT):
    """warpAffine for 2x3, warpPerspective for 3x3 (gyro)."""
    if M.shape[0] == 3:
        return cv2.warpPerspective(img, M, size, flags=flags, borderMode=border)
    return cv2.warpAffine(img, M, size, flags=flags, borderMode=border)


CLIP_ANIMS = ["none", "slow_zoom", "zoom_out", "punch_in", "drift", "pan_left", "pan_right",
              "pan_up", "pan_down", "ken_burns", "sway", "breathe",
              "crash_zoom", "zoom_bounce", "rotate_in", "tilt_drift", "dolly_out", "beat_pulse", "whip_in", "float", "move"]
CLIP_ANIM_LABELS = ["None", "Slow zoom in", "Slow zoom out", "Punch in", "Drift", "Pan left", "Pan right",
                    "Pan up", "Pan down", "Ken Burns", "Sway", "Breathe",
                    "Crash zoom", "Zoom bounce", "Rotate in", "Tilt drift", "Dolly out", "Beat pulse", "Whip in", "Float",
                    "Custom move (start to end)"]


def _kenburns(img, anim, i):
    """Camera moves applied to the finished frame. `anim` = (kind, first_frame, n_frames)."""
    kind, a0, n = anim[:3]
    t = min(1.0, max(0.0, (i - a0) / max(1, n - 1)))
    e = t * t * (3 - 2 * t)                       # smoothstep
    h, w = img.shape[:2]
    z, dx, dy, rot = 1.0, 0.0, 0.0, 0.0
    if kind == "crash_zoom":                       # a fast zoom that lands hard in the first 0.4 of the clip
        k = min(1.0, t / 0.18)
        z = 1 + 0.45 * (1 - (1 - k) ** 3)
    elif kind == "zoom_bounce":                    # overshoot and settle (a spring)
        z = 1.08 + 0.12 * math.exp(-t * 9) * math.cos(t * 26)
    elif kind == "rotate_in":
        k = 1 - (1 - min(1.0, t / 0.35)) ** 3
        rot, z = 6.0 * (1 - k), 1.18 - 0.08 * k
    elif kind == "tilt_drift":
        rot, z = (e - 0.5) * 4.0, 1.12
    elif kind == "dolly_out":
        k = 1 - (1 - min(1.0, t / 0.4)) ** 3
        z = 1.35 - 0.3 * k
    elif kind == "beat_pulse":                     # a punch every half second (120 BPM)
        ph = ((i - a0) / 15.0) % 1.0
        z = 1.04 + 0.06 * math.exp(-ph * 7)
    elif kind == "whip_in":                        # slides in from the side with a motion-blur feel
        k = 1 - (1 - min(1.0, t / 0.2)) ** 4
        z, dx = 1.06, (1 - k) * 0.5 * w
    elif kind == "float":
        z = 1.09
        dx = math.sin(t * math.pi * 1.3) * 0.015 * w
        dy = math.sin(t * math.pi * 2.1 + 1) * 0.012 * h
        rot = math.sin(t * math.pi * 1.7) * 0.6
    elif kind == "move":                           # simple keyframes: where the picture starts and where it ends
        m = (anim[3] if len(anim) > 3 and isinstance(anim[3], dict) else {}) or {}
        z0, z1 = max(100, m.get("z0", 100)) / 100, max(100, m.get("z1", 125)) / 100
        z = z0 + (z1 - z0) * e
        fx = (m.get("x0", 0) + (m.get("x1", 0) - m.get("x0", 0)) * e) / 100       # -50..50: where the centre looks
        fy = (m.get("y0", 0) + (m.get("y1", 0) - m.get("y0", 0)) * e) / 100
        lim = (z - 1) / (2 * z)                                                    # never past the picture's edge
        fx, fy = max(-lim, min(lim, fx)), max(-lim, min(lim, fy))
        dx, dy = -fx * w * z, -fy * h * z
    elif kind == "slow_zoom":
        z = 1 + 0.12 * e
    elif kind == "zoom_out":
        z = 1.14 - 0.12 * e
    elif kind == "punch_in":
        z = 1 + 0.25 * min(1.0, t * 5) ** 0.5 if t < 0.2 else 1.25
    elif kind == "drift":
        z, dx = 1.08, (e - 0.5) * 0.04 * w
    elif kind in ("pan_left", "pan_right"):
        z = 1.12
        dx = (e - 0.5) * 0.085 * w * (1 if kind == "pan_right" else -1)
    elif kind in ("pan_up", "pan_down"):
        z = 1.12
        dy = (e - 0.5) * 0.085 * h * (1 if kind == "pan_down" else -1)
    elif kind == "ken_burns":                      # zoom and drift together, the classic photo move
        z = 1 + 0.16 * e
        dx, dy = (e - 0.5) * 0.05 * w, (0.5 - e) * 0.035 * h
    elif kind == "sway":
        z = 1.07
        dx = math.sin(t * math.pi * 2) * 0.012 * w
        dy = math.cos(t * math.pi * 2) * 0.008 * h
    elif kind == "breathe":
        z = 1.05 + 0.03 * (0.5 - 0.5 * math.cos(t * math.pi * 2))
    if z == 1.0 and dx == 0.0 and dy == 0.0 and rot == 0.0:
        return img
    M = cv2.getRotationMatrix2D((w / 2, h / 2), rot, z)
    M[:, 2] += (dx, dy)
    out = cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    if kind == "whip_in" and t < 0.2:              # horizontal motion blur while it whips in
        k = int((1 - t / 0.2) * 0.06 * w) | 1
        if k > 1:
            out = cv2.blur(out, (k, 1))
    return out


def _grid_points(g, rows=4, cols=6, per=14):
    """Spread features over the whole frame so one moving object can't dominate."""
    h, w = g.shape
    out = []
    for r in range(rows):
        for c in range(cols):
            y0, y1, x0, x1 = r * h // rows, (r + 1) * h // rows, c * w // cols, (c + 1) * w // cols
            p = cv2.goodFeaturesToTrack(g[y0:y1, x0:x1], per, 0.01, 8, blockSize=3)
            if p is not None:
                out.append(p + np.array([[x0, y0]], np.float32))
    return np.concatenate(out).astype(np.float32) if out else None


@dataclass
class Plan:
    corr: np.ndarray    # (n,3) dx, dy, da per frame (includes subject lock)
    zoom: np.ndarray    # (n,)
    mode: str
    rs: float
    subject: str | None
    look: object = None             # Look (Clone Vibe) or None
    look_strength: float = 0.85
    aspects: tuple = ()             # companion / export aspects, e.g. ("9:16", "1:1")
    windows: dict = field(default_factory=dict)   # aspect -> (x0[], y0[], cw, ch) in stabilized coords
    homs: object = None             # (n,3,3) gyro homographies (source -> output, zoom included) or None
    ai_fill: bool = False           # FILL mode: neural inpainting for what neighbouring frames cannot cover
    anim: tuple = ()                # (kind, first_frame, n_frames) Ken-Burns style move on the finished frame
    grade: object = None            # grade.Grade - colour grading, applied after the geometry
    mask: object = None             # grade.Mask - where the grade lands, or a local blur/darken/...
    fx: dict = field(default_factory=dict)   # fx.py creative effects {key: 0..100}, applied last
    layers: object = None           # (layers, in_f, mattes or None, clip seconds): fx_layers.py effect layers, after fx
    bg: object = None               # (mattes, mode, amount, colour, image): video_bg.py background replacement
    chroma: object = None           # (settings, in_f, cache): chroma.py green screen
    pip: object = None              # (settings, in_f, chroma settings): pip.py picture in picture


class Stabilizer:
    def __init__(self, path: str):
        self.path = path
        cap = cv2.VideoCapture(path)
        if not cap.isOpened():
            raise IOError(f"Cannot open video: {path}")
        ok, frame = cap.read()
        if not ok:
            raise IOError("Video has no readable frames")
        self.h, self.w = frame.shape[:2]
        self.fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        self.n_est = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        cap.release()
        self.proxy: str | None = None
        self.motion = self.steps = self.vel = self.conf = None
        self.subj = None
        self.centers = None
        self.gyro = None
        self._gyro_active = False
        self.plan_: Plan | None = None
        self._pfs = None
        self._pw = 0

    @property
    def n(self) -> int:
        return 0 if self.motion is None else len(self.motion)

    @property
    def read_path(self) -> str:
        return self.proxy or self.path

    # -------------------------------------------------------------------- proxy
    def make_proxy(self, progress=None, cancel=None, width: int = 960, min_source_width: int = 1500) -> bool:
        """Light copy of big footage: smooth preview + much faster analysis. Returns True if created."""
        ff = ffmpeg_path()
        if not ff or self.w < min_source_width:
            return False
        key = hashlib.md5(f"{self.path}{os.path.getmtime(self.path)}{width}".encode()).hexdigest()[:12]
        out = os.path.join(tempfile.gettempdir(), f"steady_proxy_{key}.mp4")
        if not os.path.isfile(out):
            tmp = out + ".part.mp4"
            cmd = [ff, "-y", "-loglevel", "error", "-i", self.path, "-vf", f"scale={width}:-2", "-an",
                   "-c:v", "libx264", "-preset", "ultrafast", "-crf", "27", "-g", "12", "-pix_fmt", "yuv420p",
                   "-fps_mode", "passthrough", "-progress", "pipe:1", tmp]
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, creationflags=_NOWIN)
            dur = self.n_est / self.fps if self.n_est else 0
            for line in p.stdout:
                if cancel and cancel():
                    p.kill()
                    raise InterruptedError
                if line.startswith("out_time_ms=") and dur and progress:
                    try:
                        progress(min(0.99, int(line.split("=")[1]) / 1e6 / dur))
                    except ValueError:
                        pass
            p.wait()
            if p.returncode != 0 or not os.path.isfile(tmp):
                return False
            os.replace(tmp, out)
        self.proxy = out
        return True

    def still(self) -> None:
        """A photo's still clip has no camera motion: fill the analysis with 'no movement' at once instead of
        tracking points across 150 identical frames."""
        n = self.n_est
        if n <= 0:
            cap = cv2.VideoCapture(self.path)
            while cap.grab():
                n += 1
            cap.release()
        n = max(1, n)
        self.steps = np.zeros((n, 3), dtype=np.float64)
        self.conf = np.ones(n)
        self.motion = np.zeros((n, 3), dtype=np.float64)
        self.vel = np.zeros((n, 3), dtype=np.float64)

    # ------------------------------------------------------------------ analyze
    def analyze(self, progress=None, cancel=None, track_width: int = 640) -> None:
        cap = cv2.VideoCapture(self.read_path)
        ok, prev = cap.read()
        sc = min(1.0, track_width / max(self.w, self.h))
        size = (max(2, int(self.w * sc)), max(2, int(self.h * sc)))
        gray = lambda f: cv2.cvtColor(cv2.resize(f, size, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        prev_g = gray(prev)
        c = np.array([self.w / 2, self.h / 2])
        steps, conf, last = [(0.0, 0.0, 0.0)], [1.0], np.zeros(3)
        self.live_steps, self.live, t_live = steps, None, 0.0     # read by the live analysis view (livescope.py)
        lsc = min(1.0, 480 / max(self.w, self.h))
        i = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            if cancel and cancel():
                cap.release()
                raise InterruptedError
            g = gray(frame)
            now = time.perf_counter()
            dbg = {} if now - t_live > 0.045 else None
            res, cf = self._estimate(prev_g, g, sc, c, dbg)
            if dbg is not None:
                t_live = now
                small = cv2.resize(frame, (max(2, int(self.w * lsc)), max(2, int(self.h * lsc))), interpolation=cv2.INTER_AREA)
                self.live = dict(i=i + 1, n=self.n_est, frame=small, scale=1.0 / sc, conf=cf, t=now, **dbg)
            if res is None:
                res, cf = last * 0.7, 0.0          # tracking failed: carry decayed motion
            last = np.array(res)
            steps.append(tuple(res))
            conf.append(cf)
            prev_g = g
            i += 1
            if progress and i % 5 == 0:
                progress(min(0.99, i / max(1, self.n_est - 1)) if self.n_est else 0.5)
        cap.release()
        self.steps = np.array(steps, dtype=np.float64)
        self.conf = np.array(conf)
        self.motion = np.cumsum(self.steps, axis=0)
        self.vel = gaussian_smooth(self.steps, 1.0)
        if progress:
            progress(1.0)

    @staticmethod
    def _estimate(pg, g, sc, c, dbg=None):
        pts = _grid_points(pg)
        if pts is None or len(pts) < 12:
            return None, 0.0
        nxt, st, _ = cv2.calcOpticalFlowPyrLK(pg, g, pts, None, winSize=(21, 21), maxLevel=3)
        bk, st2, _ = cv2.calcOpticalFlowPyrLK(g, pg, nxt, None, winSize=(21, 21), maxLevel=3)
        fb = np.linalg.norm((bk - pts).reshape(-1, 2), axis=1)
        good = (st.ravel() == 1) & (st2.ravel() == 1) & (fb < 1.0)      # forward-backward check
        if good.sum() < 10:
            return None, 0.0
        p0, p1 = pts[good], nxt[good]
        M, inl = cv2.estimateAffinePartial2D(p0, p1, method=cv2.RANSAC, ransacReprojThreshold=3.0, maxIters=600)
        if M is None or inl is None or inl.sum() < 8:
            return None, 0.0
        inl = inl.ravel() == 1
        if dbg is not None:                         # what the live view draws: kept points, their motion, rejected ones
            dbg.update(p0=p0[inl].reshape(-1, 2) / sc, p1=p1[inl].reshape(-1, 2) / sc,
                       rej=np.vstack([p1[~inl].reshape(-1, 2), nxt[~good].reshape(-1, 2)]) / sc)
        M2 = cv2.estimateAffinePartial2D(p0[inl], p1[inl], method=cv2.LMEDS)[0]   # 2nd pass refit
        M = M2 if M2 is not None else M
        a = math.atan2(M[1, 0], M[0, 0])
        R = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
        t = M[:, 2] / sc
        tc = R @ c + t - c
        return (float(tc[0]), float(tc[1]), a), float(inl.mean())

    def suggest_smoothness(self) -> int:
        """Heuristic: shakier footage -> stronger smoothing."""
        hf = self.motion[:, :2] - gaussian_smooth(self.motion[:, :2], max(1.0, 0.4 * self.fps))
        jit = float(np.sqrt((hf ** 2).sum(1).mean())) / self.w * 100
        return int(np.clip(28 + 25 * jit, 25, 90))

    # ------------------------------------------------------------------ subject
    def track_subject(self, idx: int, mask, progress=None, cancel=None, tw: int = 960, precise: bool = True,
                      smooth: float = 0.0) -> None:
        """mask: uint8 array (any size, same aspect as the video), >0 = the subject shape drawn on frame idx."""
        n = self.n
        sc = min(1.0, tw / max(self.w, self.h))
        size = (max(2, int(self.w * sc)), max(2, int(self.h * sc)))
        m0 = cv2.resize((np.asarray(mask) > 0).astype(np.uint8) * 255, size, interpolation=cv2.INTER_NEAREST)
        if m0.sum() < 255 * 20:
            raise ValueError("The shape is too small to track")
        prep = lambda f: cv2.resize(f, size, interpolation=cv2.INTER_AREA)
        cap = cv2.VideoCapture(self.read_path)
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, f0 = cap.read()
        f0 = prep(f0)
        g = lambda f: cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
        Ms = [None] * n
        Ms[idx] = np.array([[1.0, 0, 0], [0, 1.0, 0]])

        def make():
            t = MaskTracker(g(f0), m0, precise)
            if t.textured:
                return t, True
            return BoxTracker(f0, m0), False

        tr, textured = make()
        done, total = 0, max(1, n - 1)
        for j in range(idx + 1, n):                                   # forward
            if cancel and cancel():
                raise InterruptedError
            ok, f = cap.read()
            if not ok:
                for k in range(j, n):
                    Ms[k] = Ms[j - 1]
                break
            f = prep(f)
            Ms[j], _ = tr.step(g(f) if textured else f, self._cam_pred(j - 1, j, sc))
            done += 1
            if progress and done % 5 == 0:
                progress(done / total)
        tr, textured = make()
        j, end = idx, idx
        while end > 0:                                                # backward, in chunks of 48
            start = max(0, end - 48)
            cap.set(cv2.CAP_PROP_POS_FRAMES, start)
            chunk = []
            for _ in range(end - start):
                ok, f = cap.read()
                if not ok:
                    break
                chunk.append(prep(f))
            for f in reversed(chunk):
                if cancel and cancel():
                    raise InterruptedError
                j -= 1
                Ms[j], _ = tr.step(g(f) if textured else f, self._cam_pred(j + 1, j, sc))
                done += 1
            if progress:
                progress(min(0.99, done / total))
            end = start
        cap.release()
        for k in range(n):                                            # safety net
            if Ms[k] is None:
                Ms[k] = Ms[k - 1] if k else np.array([[1.0, 0, 0], [0, 1.0, 0]])
        ys, xs = np.nonzero(m0)
        c0 = np.array([xs.mean(), ys.mean()])
        Ms = smooth_track(Ms, c0, smooth)
        Mf = [np.hstack([M[:, :2], (M[:, 2] / sc)[:, None]]) for M in Ms]        # tracking px -> full-res px
        cnts, _ = cv2.findContours(m0, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cnt = max(cnts, key=cv2.contourArea)
        poly0 = cv2.approxPolyDP(cnt, 1.5, True).reshape(-1, 2).astype(np.float64) / sc
        c0f = c0 / sc
        centers = np.array([M[:, :2] @ c0f + M[:, 2] for M in Mf])
        self.subj = dict(centers=centers, M=np.array(Mf), poly0=poly0, c0=c0f, idx=idx, textured=textured)
        if progress:
            progress(1.0)

    def _cam_pred(self, j_from: int, j_to: int, sc: float):
        """Camera motion j_from -> j_to (adjacent frames) as a 2x3 in tracking px, from analyze()."""
        fwd = j_to > j_from
        k = j_to if fwd else j_from
        dx, dy, da = self.steps[k]
        A = _rot_matrix(da, 1.0, (dx * sc, dy * sc), (self.w * sc / 2, self.h * sc / 2))
        return A if fwd else np.linalg.inv(_h3(A))[:2]

    def fit_look(self, look, samples: int = 8):
        """Fit Clone Vibe statistics on a few footage frames once (no per-frame flicker)."""
        cap = cv2.VideoCapture(self.read_path)
        n = max(1, self.n or self.n_est)
        frames = []
        for k in np.linspace(0, n - 1, samples).astype(int):
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(k))
            ok, f = cap.read()
            if ok:
                sc = min(1.0, 640 / f.shape[1])
                frames.append(cv2.resize(f, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA) if sc < 1 else f)
        cap.release()
        look.fit(frames)
        return look

    def ensure_centers(self, progress=None, cancel=None):
        from . import framing
        self.centers = framing.auto_centers(self, progress=progress, cancel=cancel)
        return self.centers

    def companions(self, i, frame, p, aspects=None):
        """Small synchronized crops of an already-rendered (stabilized) preview frame, one per aspect."""
        from . import framing
        out = {}
        sc = frame.shape[1] / self.w
        for a in (aspects or p.aspects):
            win = p.windows.get(a)
            if win is None:
                continue
            x0, y0, cw, ch = win
            ow = {"9:16": 216, "1:1": 270, "16:9": 400}[a]
            oh = int(round(ow * ch / cw))
            out[a] = framing.render_crop(frame, x0[min(i, len(x0) - 1)] * sc, y0[min(i, len(y0) - 1)] * sc, cw * sc, ch * sc, ow, oh)
        return out

    def load_gyro(self, path=None, progress=None):
        """Load IMU data (GoPro GPMF inside the video if path is None, or a .gcsv/.csv file) and calibrate it to the picture.
        Needs analyze() first. Returns the calibration report."""
        from . import gyro as G
        assert self.steps is not None, "analyze() first"
        g = G.load(path or self.path)
        self.gyro = G.Gyro(g, self.steps, self.fps, self.w, self.h)
        return dict(self.gyro.cal, fit=self.gyro.fit, convention=self.gyro.conv, samples=len(g["t"]), rate=g.get("rate"))

    def clear_subject(self):
        self.subj = None

    # --------------------------------------------------------------------- plan
    def plan(self, smoothness: float = 50, mode: str = MODE_CROP, level: bool = False, rolling: bool = False,
             subject: str | None = None, max_zoom: float = 1.6, axes=(True, True, True), rs_amount: float = 0.6,
             subject_strength: float = 1.0, look=None, look_strength: float = 0.85, aspects=(),
             frame_smooth: float = 0.6, frame_zoom: float = 1.0, use_gyro: bool = False, ai_fill: bool = False) -> Plan:
        assert self.motion is not None, "call analyze() first"
        sigma = max(0.5, (0.08 + (smoothness / 100.0) ** 1.5 * 2.2) * self.fps)
        if use_gyro and self.gyro is not None:
            Hs, z = self.gyro.plan(sigma, axes, level, max_zoom if mode == MODE_CROP else 1.0)
            n = len(Hs)
            Z = np.stack([np.array([[zz, 0, self.w / 2 * (1 - zz)], [0, zz, self.h / 2 * (1 - zz)], [0, 0, 1.0]]) for zz in (z if mode == MODE_CROP else np.ones(n))])
            plan = Plan(corr=np.zeros((n, 3)), zoom=(z if mode == MODE_CROP else np.ones(n)), mode=mode, rs=0.0, subject=None, look=look,
                        look_strength=look_strength, aspects=tuple(aspects), homs=Z @ Hs, ai_fill=ai_fill)
            if aspects and self.centers is not None:
                from . import framing
                for a in aspects:
                    plan.windows[a] = framing.windows(self, plan, self.centers, a, frame_smooth, frame_zoom)
            self.plan_ = plan
            return plan
        corr0 = gaussian_smooth(self.motion, sigma) - self.motion
        if level:
            corr0[:, 2] = -self.motion[:, 2]                  # horizon lock: remove all roll
        corr0 = corr0 * np.array([1.0 if a else 0.0 for a in (axes[0], axes[1], axes[2])])
        corr = corr0.copy()
        zoom = self._zoom(corr, sigma, mode, max_zoom)
        if subject and self.subj is not None:
            s, c = self.subj["centers"], np.array([self.w / 2, self.h / 2])
            for _ in range(3):
                a = corr0[:, 2]
                ca, sa = np.cos(a) * zoom, np.sin(a) * zoom
                d = s - c
                base = np.stack([ca * d[:, 0] - sa * d[:, 1], sa * d[:, 0] + ca * d[:, 1]], 1) + c + corr0[:, :2]
                target = c[None, :].repeat(len(s), 0) if subject == SUBJ_CENTER else gaussian_smooth(base, sigma)
                corr = corr0.copy()
                corr[:, :2] += (target - base) * subject_strength
                zoom = self._zoom(corr, sigma, mode, max_zoom)
        if mode == MODE_CROP:
            # keep the picture covered: never ask for more shift than max_zoom can hide (soft limit, no jerks)
            lim = np.array([(max_zoom - 1) * self.w / 2, (max_zoom - 1) * self.h / 2]) * 0.9
            corr[:, :2] = lim * np.tanh(corr[:, :2] / lim)
            zoom = self._zoom(corr, sigma, mode, max_zoom)
        plan = Plan(corr=corr, zoom=zoom, mode=mode, rs=rs_amount if rolling else 0.0, subject=subject,
                    look=look, look_strength=look_strength, aspects=tuple(aspects), ai_fill=ai_fill)
        if aspects and self.centers is not None:
            from . import framing
            for a in aspects:
                plan.windows[a] = framing.windows(self, plan, self.centers, a, frame_smooth, frame_zoom)
        self.plan_ = plan
        return plan

    def _zoom(self, corr, sigma, mode, max_zoom):
        if mode != MODE_CROP:
            return np.ones(len(corr))
        hw, hh = self.w / 2, self.h / 2
        z = np.ones(len(corr))
        for qx, qy in ((-hw, -hh), (hw, -hh), (-hw, hh), (hw, hh)):
            ux, uy = qx - corr[:, 0], qy - corr[:, 1]
            ca, sa = np.cos(-corr[:, 2]), np.sin(-corr[:, 2])
            z = np.maximum(z, np.maximum(np.abs(ca * ux - sa * uy) / hw, np.abs(sa * ux + ca * uy) / hh))
        r = int(math.ceil(sigma * 3))
        mx = np.lib.stride_tricks.sliding_window_view(np.pad(z, (r, r), mode="edge"), 2 * r + 1).max(axis=1)
        return np.clip(gaussian_smooth(mx[:, None], max(1.0, sigma))[:, 0], 1.0, max_zoom)

    # ------------------------------------------------------------------- render
    @staticmethod
    def _M(p, i, w, h, sc):
        dx, dy, da = p.corr[i]
        return _rot_matrix(da, float(p.zoom[i]), (dx * sc, dy * sc), (w / 2, h / 2))

    def _T3(self, j, w, h, sc):
        if self.gyro is not None and self._gyro_active:
            K = self.gyro.K(sc)
            R0, Rj = self.gyro.R[0], self.gyro.R[j]
            r = (Rj.inv() * R0) if self.gyro.conv == 0 else (Rj * R0.inv())
            return K @ r.as_matrix() @ np.linalg.inv(K)
        x, y, a = self.motion[j]
        return _h3(_rot_matrix(a, 1.0, (x * sc, y * sc), (w / 2, h / 2)))

    def render(self, i: int, fs: FrameSource, p: Plan | None = None) -> np.ndarray:
        p = p or self.plan_
        out = self._render_core(i, fs, p)
        if p.anim and p.anim[0] != 'none':
            out = _kenburns(out, p.anim, i)
        if p.look is not None and p.look_strength > 0:
            out = p.look.apply(out, p.look_strength)
        if p.grade is not None or (p.mask is not None and getattr(p.mask, "on", False)):
            from .grade import process as _grade_process
            out = _grade_process(out, p.grade, p.mask)
        if p.fx:
            from .fx import apply_stack
            out = apply_stack(out, p.fx, i, self.fps)
        if p.layers is not None and p.layers[0]:
            from . import fx_layers as FL
            lay, in_f, mattes, dur = p.layers
            mf = None
            if mattes is not None:
                from . import video_bg as VB
                mf = (lambda: VB.frame_matte(mattes, i))
            out = FL.apply(out, lay, i, self.fps, (i - in_f) / self.fps, dur, mf)
        if p.pip is not None:                            # last, so the inset is not graded or moved with the clip
            from . import pip as PIP
            out = PIP.apply(out, p.pip[0], (i - p.pip[1]) / self.fps, p.pip[2])
        return out

    def _render_core(self, i: int, fs: FrameSource, p: Plan) -> np.ndarray:
        i = min(max(i, 0), self.n - 1)
        src = fs.get(i)
        if p.bg is not None and src is not None:          # background out first, so the shake fix moves both together
            from . import video_bg as VB
            m = VB.frame_matte(p.bg[0], i)
            if m is not None:
                src = VB.composite(src, m, *p.bg[1:])
        if p.chroma is not None and src is not None:      # green screen, before the shake fix for the same reason
            from . import chroma as CK
            src = CK.apply(src, p.chroma[0], (i - p.chroma[1]) / self.fps, p.chroma[2])
        h, w = src.shape[:2]
        sc = w / self.w
        if p.rs:
            src = rs_correct(src, self.vel[i, 0] * sc, self.vel[i, 1] * sc, p.rs)
        if p.homs is not None:
            S = np.diag([sc, sc, 1.0])
            M = S @ p.homs[i] @ np.linalg.inv(S)
            self._gyro_active = True
        else:
            M = self._M(p, i, w, h, sc)
            self._gyro_active = False
        if p.mode == MODE_CROP:
            return _wp(src, M, (w, h), border=cv2.BORDER_REPLICATE)
        if p.mode == MODE_KEEP:
            return _wp(src, M, (w, h), border=cv2.BORDER_REFLECT_101)
        self._neural = None
        if p.ai_fill:
            from . import neural_fill
            self._neural = neural_fill.get()
        return self._fill(i, src, M, fs, w, h, sc)

    def _fill(self, i, src, M, fs, w, h, sc, K: int = 10):
        out = _wp(src, M, (w, h))
        ones = np.full((h, w), 255, np.uint8)
        valid = _wp(ones, M, (w, h)) >= 254
        if valid.all():
            return out
        M3 = M if M.shape[0] == 3 else _h3(M)
        Ti = self._T3(i, w, h, sc)

        def neighbours():
            for d in range(1, K + 1):
                for j in (i - d, i + d):
                    if 0 <= j < self.n:
                        fj = fs.get(j)
                        if fj is None:
                            continue
                        A = M3 @ Ti @ np.linalg.inv(self._T3(j, w, h, sc))
                        A = A if self._gyro_active else A[:2]
                        yield (_wp(fj, A, (w, h)), _wp(ones, A, (w, h)))

        return fill_edges(out, valid, neighbours(), neural=getattr(self, '_neural', None))

    def preview_frame(self, i: int, width: int = 960, p: Plan | None = None):
        """(original, stabilized) at preview size, for the UI."""
        p = p or self.plan_
        if self._pfs is None or self._pw != width:
            if self._pfs:
                self._pfs.close()
            cap = cv2.VideoCapture(self.read_path)
            src_w = cap.get(cv2.CAP_PROP_FRAME_WIDTH) or self.w
            cap.release()
            self._pfs, self._pw = FrameSource(self.read_path, min(1.0, width / src_w), cap=40), width
        a = self._pfs.get(i)
        return (None, None) if a is None else (a, self.render(i, self._pfs, p))

    def subject_view(self, i: int, width: int = 960, p: Plan | None = None):
        """Subject outline in preview px: (raw polygon, stabilized polygon)."""
        p = p or self.plan_
        s = self.subj
        if s is None or p is None:
            return None
        sc = min(1.0, width / self.w)
        w, h = int(self.w * sc), int(self.h * sc)
        M = s["M"][i]
        poly = (s["poly0"] @ M[:, :2].T + M[:, 2]) * sc
        Mo = self._M(p, i, w, h, sc)
        return poly, poly @ Mo[:, :2].T + Mo[:, 2]

    # ------------------------------------------------------------------- export
    def export(self, out_path: str, quality: int = 18, encoder: str = "auto", upscale=None,
               progress=None, cancel=None, plan: Plan | None = None, **kw) -> None:
        self.export_many([dict(path=out_path)], quality, encoder, upscale, progress, cancel, plan, **kw)

    def has_audio(self) -> bool:
        ff = ffmpeg_path()
        if not ff:
            return False
        r = subprocess.run([ff, "-hide_banner", "-i", self.path], capture_output=True, text=True, creationflags=_NOWIN)
        return "Audio:" in r.stderr

    def export_many(self, outs, quality=18, encoder="auto", upscale=None, progress=None, cancel=None, plan=None,
                    frames=None, texts=None, time0=0.0, audio=None, fit_size=None, ensure_audio=False, remap=None,
                    speed=1.0):
        """Render once, write several outputs. outs: [dict(path, aspect=None|'9:16'|'1:1'|'16:9', size=(w,h)|None)].
        frames=(a,b) exports a range; texts/time0 burn titles; audio = AudioRack; fit_size letterboxes to a project size.
        remap: float source-frame offsets from a, one per OUTPUT frame (speed.mapping) - retimed clips; slow
        parts are frame-blended. speed: the constant speed when there is no ramp (keeps the sound's pitch)."""
        from . import framing, titles
        p = plan or self.plan_
        assert p is not None
        a0, b0 = frames or (0, self.n)
        ff = ffmpeg_path()
        fs = FrameSource(self.path, 1.0, cap=40)
        has_a = self.has_audio() if ff else False
        a_audio = a0
        if remap is not None:
            remap = np.asarray(remap, np.float64)
            dur = len(remap) / self.fps
            if audio is not None and not audio.mute and ff and (has_a or getattr(audio, "replace", "")):
                audio = self._retimed_audio(audio, a0, remap, speed)
                a_audio = 0
        else:
            dur = (b0 - a0) / self.fps
        enc = (detect_encoder(ff) if encoder == "auto" else encoder) if ff else None
        pipes = []
        for o in outs:
            asp = o.get("aspect")
            if asp and asp not in p.windows:
                raise ValueError(f"Plan has no framing windows for {asp}")
            if o.get("size"):
                size = o["size"]
            elif asp:
                size = framing.OUT_SIZES[asp]
            elif upscale:
                size = upscale.out_size(self.w, self.h)
            else:
                size = fit_size or (self.w, self.h)
            size = (size[0] // 2 * 2, size[1] // 2 * 2)
            pipes.append(_Pipe(self, o["path"], size, ff, enc, quality, has_a or bool(getattr(audio, "replace", "")),
                               ensure_audio, audio, a_audio, dur))
        cache = OrderedDict()

        def frame_at(i):
            if i not in cache:
                cache[i] = self.render(i, fs, p)
                while len(cache) > 3:
                    cache.popitem(last=False)
            return cache[i]
        order = list(range(a0, b0)) if remap is None else list(range(len(remap)))
        flow = None
        try:
            for k in order:
                if cancel and cancel():
                    raise InterruptedError
                if remap is None:
                    i = k
                    if fs.get(i) is None:
                        break
                    full = self.render(i, fs, p)
                else:
                    s_ = a0 + remap[k]
                    i = min(int(s_), self.n - 1)
                    fr = s_ - i
                    if fs.get(i) is None:
                        break
                    full = frame_at(i)
                    if 0.08 < fr < 0.92 and i + 1 < self.n and fs.get(i + 1) is not None:   # in-between frame
                        try:                                    # smooth slow motion: along the motion (interp.py)
                            if flow is None:
                                from .interp import FlowInterp
                                flow = FlowInterp()
                            full = flow.frame(i, full, frame_at(i + 1), fr)
                        except Exception:                       # anything odd: the old cross-fade
                            full = cv2.addWeighted(full, 1 - fr, frame_at(i + 1), fr, 0)
                for o, pp in zip(outs, pipes):
                    asp = o.get("aspect")
                    if asp:
                        x0, y0, cw, ch = p.windows[asp]
                        img = framing.render_crop(full, x0[i], y0[i], cw, ch, *pp.size)
                    elif upscale and o is outs[0] or (upscale and not asp):
                        img = upscale(full)
                        if img.shape[1] != pp.size[0] or img.shape[0] != pp.size[1]:
                            img = _fit(img, pp.size)
                    else:
                        img = full if (full.shape[1], full.shape[0]) == pp.size else _fit(full, pp.size)
                    if texts:
                        img = titles.overlay(img, texts, time0 + ((i - a0) if remap is None else k) / self.fps)
                    pp.write(img, cancel)
                if progress:
                    progress(((k - a0) if remap is None else k) / max(1, len(order) - 1))
        except BaseException:
            for pp in pipes:
                pp.kill()
            raise
        finally:
            fs.close()
            for pp in pipes:
                pp.close()
        if progress:
            progress(1.0)


def _retimed_audio_impl(st, rack, a0, remap, speed):
    """A WAV of the clip's sound retimed like its picture; returned as a copy of the rack that plays it."""
    import copy as _copy
    from . import audio_fx as A
    from .speed import remap_audio
    src = rack.replace if getattr(rack, "replace", "") and os.path.isfile(rack.replace) else st.path
    span = (remap[-1] + 2) / st.fps
    try:
        buf = A.load(src, a0 / st.fps, span)
    except Exception:                                           # noqa - no sound: leave it as it was
        return rack
    const = float(speed) if np.allclose(np.diff(remap), np.diff(remap)[0] if len(remap) > 1 else 1, atol=1e-6) else None
    out = remap_audio(buf, A.SR, st.fps, remap, const)
    path = os.path.join(tempfile.gettempdir(), f"steady_retime_{os.getpid()}_{abs(hash((src, a0, len(remap), float(remap[-1])))) % 10**9}.wav")
    A.save(path, out)
    r = _copy.copy(rack)
    r.replace = path
    return r


Stabilizer._retimed_audio = lambda self, rack, a0, remap, speed: _retimed_audio_impl(self, rack, a0, remap, speed)


def _fit(img, size):
    """Scale to fit inside size, centred on black (letterbox)."""
    h, w = img.shape[:2]
    s = min(size[0] / w, size[1] / h)
    nw, nh = max(2, int(round(w * s))), max(2, int(round(h * s)))
    r = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
    out = np.zeros((size[1], size[0], 3), np.uint8)
    y, x = (size[1] - nh) // 2, (size[0] - nw) // 2
    out[y:y + nh, x:x + nw] = r
    return out


def audio_filter(rack, dur):
    if rack is None:
        return None
    parts = []
    if rack.mute:
        return "volume=0"
    if rack.normalize:
        parts.append("loudnorm=I=-16:TP=-1.5:LRA=11")
    if rack.gain_db:
        parts.append(f"volume={rack.gain_db}dB")
    if rack.fade_in > 0:
        parts.append(f"afade=t=in:st=0:d={rack.fade_in}")
    if rack.fade_out > 0:
        parts.append(f"afade=t=out:st={max(0.0, dur - rack.fade_out):.3f}:d={rack.fade_out}")
    if getattr(rack, "chain", None):
        from .audio_fx import export_chain
        ch = export_chain(rack.chain)
        if ch:
            parts.insert(0, ch)                       # the one-click tools first, then gain and fades
    return ",".join(parts) or None


class _Pipe:
    """One output file: raw frames -> FFmpeg (threaded writer) or OpenCV fallback."""

    def __init__(self, st, path, size, ff, enc, quality, has_audio, ensure_audio, rack, a0, dur):
        self.size, self.proc, self.writer, self.err = size, None, None, []
        self.q = queue.Queue(8)
        if not ff:
            self.writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), st.fps, size)
            return
        cmd = [ff, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{size[0]}x{size[1]}",
               "-r", f"{st.fps}", "-i", "-"]
        amap = ["-map", "0:v"]
        rep = getattr(rack, "replace", "") if rack is not None else ""
        if rep and os.path.isfile(rep):                 # sound edited in the Audio studio (same timeline as the source)
            cmd += ["-ss", f"{a0 / st.fps:.3f}", "-t", f"{dur:.3f}", "-i", rep]
            amap += ["-map", "1:a"]
        elif has_audio:
            cmd += ["-ss", f"{a0 / st.fps:.3f}", "-t", f"{dur:.3f}", "-i", st.path]
            amap += ["-map", "1:a"]
        elif ensure_audio:
            cmd += ["-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
            amap += ["-map", "1:a"]
        af = audio_filter(rack, dur) if len(amap) > 2 else None
        cmd += amap + _enc_args(enc, quality) + ["-pix_fmt", "yuv420p"]
        if len(amap) > 2:
            cmd += (["-af", af] if af else []) + ["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-shortest"]
        cmd += ["-movflags", "+faststart", path]
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, creationflags=_NOWIN)
        self.th = threading.Thread(target=self._pump, daemon=True)
        self.th.start()

    def _pump(self):
        while True:
            b = self.q.get()
            if b is None:
                return
            try:
                self.proc.stdin.write(b)
            except Exception as e:      # noqa
                self.err.append(e)
                return

    def write(self, img, cancel=None):
        if self.writer:
            self.writer.write(img)
            return
        data = np.ascontiguousarray(img).tobytes()
        while True:
            try:
                self.q.put(data, timeout=0.5)
                return
            except queue.Full:
                if self.err:
                    raise RuntimeError("Encoder stopped unexpectedly")
                if cancel and cancel():
                    raise InterruptedError

    def kill(self):
        if self.proc:
            self.proc.kill()

    def close(self):
        if self.writer:
            self.writer.release()
            return
        self.q.put(None)
        self.th.join(timeout=30)
        try:
            self.proc.stdin.close()
        except Exception:
            pass
        self.proc.wait()
