"""Gyro stabilization: real camera rotation from the IMU (GoPro GPMF, Gyroflow .gcsv, plain CSV).

 1. read angular velocity samples
 2. CALIBRATE against the video: axis permutation/signs, time offset and focal length are fitted by correlating the gyro
    with the motion measured in the picture (so nobody has to know the camera's axis conventions)
 3. integrate to orientation, smooth the orientation in rotation space, and warp every frame with the homography
    K * R_smooth^-1 * R_actual * K^-1  (a true 3-D correction; no parallax-free-plane assumption, fixes perspective too)"""
import itertools
import os
import re
import struct
import subprocess
import tempfile

import numpy as np
from scipy.spatial.transform import Rotation as Rot, Slerp

from .util import gaussian_smooth


# ---------------------------------------------------------------- GPMF
_FMT = {"b": ("b", 1), "B": ("B", 1), "s": (">h", 2), "S": (">H", 2), "l": (">i", 4), "L": (">I", 4), "f": (">f", 4), "d": (">d", 8),
        "j": (">q", 8), "J": (">Q", 8)}


def _klv(data, off=0, end=None):
    end = len(data) if end is None else end
    while off + 8 <= end:
        key = data[off:off + 4].decode("latin1")
        typ, size, rep = chr(data[off + 4]), data[off + 5], struct.unpack(">H", data[off + 6:off + 8])[0]
        n = size * rep
        yield key, typ, size, rep, off + 8, n
        off += 8 + ((n + 3) & ~3)


def parse_gpmf(data):
    """-> dict(t=(M,), w=(M,3) rad/s in the sensor's own axis order, orin=str|None) from raw GPMF bytes."""
    chunks, scal, orin = [], 1.0, None

    def walk(off, end):
        nonlocal scal, orin
        local_scal, local_stmp, local_orin = None, None, None
        for key, typ, size, rep, o, n in _klv(data, off, end):
            if typ == "\0":
                if key == "STRM":
                    s = _strm(o, o + n)
                    if s is not None:
                        chunks.append(s)
                else:
                    walk(o, o + n)

    def _strm(off, end):
        scale, stmp, gyro, orin_ = None, None, None, None
        for key, typ, size, rep, o, n in _klv(data, off, end):
            if key == "SCAL":
                f, sz = _FMT[typ]
                scale = np.array([struct.unpack(f, data[o + k * sz:o + (k + 1) * sz])[0] for k in range(rep)], float)
            elif key == "STMP":
                stmp = struct.unpack(">Q", data[o:o + 8])[0] * 1e-6
            elif key == "ORIN":
                orin_ = data[o:o + n].decode("latin1")
            elif key == "GYRO":
                f, sz = _FMT[typ]
                cnt = size // sz
                arr = np.array(struct.unpack(f">{rep * cnt}" + f[-1] if f.startswith(">") else f"{rep * cnt}{f}", data[o:o + n]), float).reshape(rep, cnt)
                gyro = arr
        if gyro is None:
            return None
        if scale is not None:
            gyro = gyro / (scale if len(scale) in (1, gyro.shape[1]) else scale[0])
        return stmp, gyro, orin_

    walk(0, len(data))
    if not chunks:
        raise ValueError("no GYRO stream found in this GPMF data")
    w = np.concatenate([c[1] for c in chunks])
    t0 = next((c[0] for c in chunks if c[0] is not None), 0.0)
    stm = [c[0] for c in chunks if c[0] is not None]
    if len(stm) >= 2:
        n_before = sum(len(c[1]) for c in chunks[:-1])
        rate = n_before / max(1e-6, stm[-1] - stm[0])
    else:
        rate = 400.0
    t = t0 + np.arange(len(w)) / rate
    return dict(t=t - t[0], w=w, orin=next((c[2] for c in chunks if c[2]), None), rate=rate)


def read_gpmf_from_video(path):
    from .core import ffmpeg_path
    ff = ffmpeg_path()
    r = subprocess.run([ff, "-hide_banner", "-i", path], capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    m = re.search(r"Stream #0:(\d+)[^\n]*gpmd", r.stderr)
    if not m:
        raise ValueError("This video has no GoPro gyro track (GPMF).")
    out = os.path.join(tempfile.mkdtemp(prefix="steady_gpmf_"), "gpmf.bin")
    subprocess.run([ff, "-y", "-loglevel", "error", "-i", path, "-map", f"0:{m.group(1)}", "-c", "copy", "-f", "data", out], check=True,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return parse_gpmf(open(out, "rb").read())


def read_gcsv(path):
    """Gyroflow .gcsv or a plain  t,gx,gy,gz  CSV (rad/s; use header  gscale  for deg/s)."""
    tscale, gscale, rows = 1.0, 1.0, []
    for line in open(path, encoding="utf-8", errors="ignore"):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        p = [x.strip() for x in line.split(",")]
        if p[0].lower() == "tscale":
            tscale = float(p[1])
        elif p[0].lower() == "gscale":
            gscale = float(p[1])
        else:
            try:
                rows.append([float(x) for x in p[:4]])
            except ValueError:
                continue
    a = np.array(rows)
    if a.shape[1] < 4 or len(a) < 10:
        raise ValueError("gyro file needs columns t,gx,gy,gz")
    return dict(t=(a[:, 0] - a[0, 0]) * tscale, w=a[:, 1:4] * gscale, orin=None, rate=len(a) / max(1e-6, (a[-1, 0] - a[0, 0]) * tscale))


def load(path):
    if path.lower().endswith((".csv", ".gcsv", ".txt")):
        return read_gcsv(path)
    return read_gpmf_from_video(path)


# ----------------------------------------------------------- calibration
def _cum(t, w):
    dt = np.diff(t, prepend=t[0])
    return np.cumsum(w * dt[:, None], axis=0)


def _delta(t, theta, times):
    return np.stack([np.interp(times[1:], t, theta[:, k]) - np.interp(times[:-1], t, theta[:, k]) for k in range(3)], 1)


def calibrate(g, steps, fps, w_px):
    """Fit axis mapping + time offset + focal length (px) of gyro `g` to the picture motion `steps` (n,3: dx,dy,da)."""
    n = len(steps)
    meas = steps[1:n]                                              # motion between frame i-1 and i, i = 1..n-1
    theta = _cum(g["t"], g["w"])
    tf = (np.arange(n) + 0.5) / fps                                   # mid-exposure of each frame (same convention as orientations())
    maps = [(p, s) for p in itertools.permutations(range(3)) for s in itertools.product((1, -1), repeat=3)]
    best = (-9.0, None, 0.0)
    mz = lambda x: (x - x.mean()) / (x.std() + 1e-9)
    m_ = [mz(meas[:, k]) for k in range(3)]
    for tau in np.arange(-1.5, 1.5001, 0.02):
        d = _delta(g["t"], theta, tf + tau)
        for p, s in maps:
            q = d[:, list(p)] * np.array(s)
            # camera axes: [pitch(x), yaw(y), roll(z)] -> picture [dy, dx, da]
            c = (-np.dot(mz(q[:, 1]), m_[0]) + np.dot(mz(q[:, 0]), m_[1]) - np.dot(mz(q[:, 2]), m_[2])) / len(meas)   # physical: dx=-f*wy, dy=+f*wx, da=-wz
            if c > best[0]:
                best = (c, (p, s), tau)
    score, (p, s), tau = best
    for tau2 in np.arange(tau - 0.02, tau + 0.0201, 0.001):           # fine offset
        d = _delta(g["t"], theta, tf + tau2)
        q = d[:, list(p)] * np.array(s)
        c = (-np.dot(mz(q[:, 1]), m_[0]) + np.dot(mz(q[:, 0]), m_[1]) - np.dot(mz(q[:, 2]), m_[2])) / len(meas)   # physical: dx=-f*wy, dy=+f*wx, da=-wz
        if c > score:
            score, tau = c, tau2
    d = _delta(g["t"], theta, tf + tau)[:, list(p)] * np.array(s)
    pred = np.concatenate([-d[:, 1], d[:, 0]])
    mea = np.concatenate([meas[:, 0], meas[:, 1]])
    f = abs(float(np.dot(mea, pred) / max(1e-12, np.dot(pred, pred))))      # px per radian = focal length
    return dict(perm=p, signs=s, offset=float(tau), f_px=f, score=float(score))


def orientations(g, cal, fps, n):
    """Camera orientation (a scipy Rotation, length n) at mid-exposure of every frame."""
    w = g["w"][:, list(cal["perm"])] * np.array(cal["signs"])
    t = g["t"]
    dt = np.diff(t, prepend=t[0])
    rots, R = [], Rot.identity()
    acc = np.empty((len(t), 4))
    for k in range(len(t)):
        R = R * Rot.from_rotvec(w[k] * dt[k])
        acc[k] = R.as_quat()
    full = Rot.from_quat(acc)
    tt = np.clip((np.arange(n) + 0.5) / fps + cal["offset"], t[0], t[-1])
    return Slerp(t, full)(tt)


class Gyro:
    def __init__(self, g, steps, fps, w_px, h_px):
        self.cal = calibrate(g, steps, fps, w_px)
        self.f_px = self.cal["f_px"]
        self.R = orientations(g, self.cal, fps, len(steps))
        self.size = (w_px, h_px)
        self.conv = 0                                           # R = camera-to-world; sign conventions were fixed by the calibration
        K = self.K(1.0)
        pts = np.array([w_px / 2, h_px / 2, 1.0])
        pm = np.array([(lambda q: (q[:2] / q[2]) - pts[:2])(self._rel(i - 1, i, K) @ pts) for i in range(1, len(steps))])
        self.fit = float((np.corrcoef(pm[:, 0], steps[1:, 0])[0, 1] + np.corrcoef(pm[:, 1], steps[1:, 1])[0, 1]) / 2)

    def K(self, s):
        w, h = self.size
        return np.array([[self.f_px * s, 0, w * s / 2], [0, self.f_px * s, h * s / 2], [0, 0, 1.0]])

    def _rel(self, i, j, K, conv=None):
        conv = self.conv if conv is None else conv
        Ri, Rj = self.R[i], self.R[j]
        r = (Rj.inv() * Ri) if conv == 0 else (Rj * Ri.inv())
        return K @ r.as_matrix() @ np.linalg.inv(K)

    def plan(self, sigma, axes=(True, True, True), level=False, max_zoom=1.6, s=1.0):
        """Per-frame homographies (source -> stabilized output, at scale s) and the zoom needed to hide borders."""
        n = len(self.R)
        R0 = self.R[0]
        rel = (R0.inv() * self.R) if self.conv == 0 else (self.R * R0.inv())
        rv = rel.as_rotvec()
        sm = gaussian_smooth(rv, sigma)
        for k in range(3):
            if not axes[(1, 0, 2)[k] if False else k]:
                sm[:, k] = rv[:, k]
        if level:
            sm[:, 2] = 0.0
        Rs = Rot.from_rotvec(sm)
        K = self.K(s)
        Hs = np.empty((n, 3, 3))
        for i in range(n):
            r = (Rs[i].inv() * rel[i]) if self.conv == 0 else (Rs[i] * rel[i].inv())
            Hs[i] = K @ r.as_matrix() @ np.linalg.inv(K)
        zoom = self.zoom(Hs, s, max_zoom, sigma)
        return Hs, zoom

    def zoom(self, Hs, s, max_zoom, sigma):
        w, h = self.size[0] * s, self.size[1] * s
        c = np.array([w / 2, h / 2])
        corners = np.array([[0, 0, 1], [w, 0, 1], [0, h, 1], [w, h, 1]], float).T
        z = np.ones(len(Hs))
        for i, H in enumerate(Hs):
            inv = np.linalg.inv(H)
            lo, hi = 1.0, max_zoom
            def ok(zz):
                Z = np.array([[zz, 0, c[0] * (1 - zz)], [0, zz, c[1] * (1 - zz)], [0, 0, 1.0]])
                q = inv @ np.linalg.inv(Z) @ corners
                q = q[:2] / q[2]
                return (q[0] >= -0.5).all() and (q[0] <= w + 0.5).all() and (q[1] >= -0.5).all() and (q[1] <= h + 0.5).all()
            if ok(lo):
                z[i] = 1.0
                continue
            for _ in range(14):
                mid = (lo + hi) / 2
                lo, hi = (lo, mid) if ok(mid) else (mid, hi)
            z[i] = hi
        r = int(np.ceil(sigma * 3))
        mx = np.lib.stride_tricks.sliding_window_view(np.pad(z, (r, r), mode="edge"), 2 * r + 1).max(axis=1)
        return np.clip(gaussian_smooth(mx[:, None], max(1.0, sigma))[:, 0], 1.0, max_zoom)
