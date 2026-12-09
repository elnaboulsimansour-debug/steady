"""Auto remove silences (jump cuts) without any download: reads the loudness of the sound 50 times a second, works
out this recording's own quiet level (room noise) and speech level, and cuts every quiet stretch longer than
`min_gap` seconds, keeping a little air (`pad`) on each side so words are never clipped."""
import os
import subprocess

import numpy as np

RATE = 8000
HOP = RATE // 50                                    # 20 ms


def levels(path, cancel=None):
    """dB level every 20 ms of a file's sound (mono, 8 kHz). Raises audio_fx.NoAudio when there is no sound."""
    from . import audio_fx as AF
    cmd = [AF.ffmpeg(), "-v", "error", "-i", os.path.abspath(path), "-vn", "-f", "s16le", "-ac", "1", "-ar", str(RATE), "-"]
    out = subprocess.run(cmd, capture_output=True, creationflags=getattr(AF, "_NOWIN", 0))
    if cancel and cancel():
        raise InterruptedError("cancelled")
    if out.returncode != 0 and not out.stdout:
        if b"does not contain any stream" in out.stderr or b"matches no streams" in out.stderr:
            raise AF.NoAudio("This file has no sound.")
        raise RuntimeError(out.stderr.decode("utf-8", "replace").strip()[-300:] or "could not read the audio")
    a = np.frombuffer(out.stdout, np.int16).astype(np.float32) / 32768
    n = len(a) // HOP
    if n == 0:
        return np.zeros(0, np.float32)
    rms = np.sqrt(np.mean(a[: n * HOP].reshape(n, HOP) ** 2, axis=1) + 1e-12)
    return (20 * np.log10(rms)).astype(np.float32)


def threshold(db, amount=50):
    """The level below which it counts as quiet, between this recording's noise floor and its speech level.
    amount 0..100: higher cuts more (also softer breaths and room tone)."""
    if len(db) == 0:
        return -60.0
    floor = float(np.percentile(db, 10))
    speech = float(np.percentile(db, 90))
    if speech - floor < 6:                          # all one level (music, or all silence): be careful
        return floor - 1
    return floor + (speech - floor) * (0.18 + 0.27 * amount / 100)


def find(db, amount=50, min_gap=0.6, pad=0.12):
    """Quiet spans [(a, b)] in seconds, ready to cut."""
    if len(db) == 0:
        return []
    th = threshold(db, amount)
    quiet = db < th
    k = 3                                           # ignore single 20 ms blips (a click, a breath peak)
    q = np.convolve(quiet.astype(np.float32), np.ones(k) / k, mode="same") > 0.5
    out, i, n = [], 0, len(q)
    step = 1 / 50
    while i < n:
        if q[i]:
            j = i
            while j < n and q[j]:
                j += 1
            a, b = i * step, j * step
            if b - a >= min_gap:
                a2 = a + pad if i > 0 else a        # a quiet start/end of the file goes completely
                b2 = b - pad if j < n else b
                if b2 - a2 > 0.05:
                    out.append((round(a2, 3), round(b2, 3)))
            i = j
        else:
            i += 1
    return out


def plan(project, cache, amount=50, min_gap=0.6, pad=0.12, cancel=None, progress=None):
    """{source path: spans} for every clip's file (each file read once; cache keeps the levels)."""
    paths = []
    for c in project.clusters:
        if c.take.path not in paths and not getattr(c.take, "photo", ""):
            paths.append(c.take.path)
    res = {}
    for k, p in enumerate(paths):
        if p not in cache:
            try:
                cache[p] = levels(p, cancel)
            except InterruptedError:
                raise
            except Exception:                       # noqa - a file without sound is simply left as it is
                cache[p] = np.zeros(0, np.float32)
        res[p] = find(cache[p], amount, min_gap, pad)
        if progress:
            progress((k + 1) / max(1, len(paths)))
    return res


def apply(project, spans_by_path):
    """Cut the spans out of every clip (last clip first so the indices stay right). Returns seconds removed."""
    before = project.length
    for ci in range(len(project.clusters) - 1, -1, -1):
        c = project.clusters[ci]
        if getattr(c, "speed", 1.0) not in (1, 1.0) or getattr(c, "ramp", "none") not in ("none", "", None):
            continue                                # a sped-up clip keeps its timing
        sp = spans_by_path.get(c.take.path)
        if sp:
            project.cut_spans(ci, sp)
    return max(0.0, before - project.length)
