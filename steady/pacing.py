"""Retention pacing: scores every moment of the timeline from cut frequency, subject motion and audio dynamics.
red = slow/static (viewers drop off), yellow = okay, green = engaging."""
import math
import subprocess

import cv2
import numpy as np

from .core import ffmpeg_path

BIN = 0.5


def analyze_media(path, max_seconds=3600):
    """Per-0.5 s features of a file: residual motion (camera-compensated) and audio level in dBFS."""
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    step = max(1, int(round(fps * 0.125)))                          # 8 samples per second
    prev, i, per = None, 0, []
    while True:
        ok = cap.grab()
        if not ok or i / fps > max_seconds:
            break
        if i % step == 0:
            ok, f = cap.retrieve()
            g = cv2.GaussianBlur(cv2.cvtColor(cv2.resize(f, (160, max(2, int(160 * f.shape[0] / f.shape[1])))), cv2.COLOR_BGR2GRAY), (3, 3), 0).astype(np.float32)
            if prev is not None:
                (sx, sy), _ = cv2.phaseCorrelate(prev, g)           # remove the camera's own shake / pan
                M = np.float32([[1, 0, -sx], [0, 1, -sy]])
                al = cv2.warpAffine(g, M, (g.shape[1], g.shape[0]), borderMode=cv2.BORDER_REPLICATE)
                per.append((i / fps, float(np.abs(al - prev).mean())))
            prev = g
        i += 1
    cap.release()
    dur = i / fps
    nb = max(1, int(math.ceil(dur / BIN)))
    mot = np.zeros(nb)
    cnt = np.zeros(nb)
    for t, m in per:
        k = min(nb - 1, int(t / BIN))
        mot[k] += m
        cnt[k] += 1
    mot = np.where(cnt > 0, mot / np.maximum(cnt, 1), 0.0)
    audio, has_audio = np.full(nb, -90.0), False
    ff = ffmpeg_path()
    r = subprocess.run([ff, "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", "8000", "-f", "f32le", "-"], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode == 0 and len(r.stdout) > 64:
        x = np.frombuffer(r.stdout, np.float32)
        has_audio = True
        n = int(8000 * BIN)
        for k in range(min(nb, len(x) // n)):
            audio[k] = 20 * math.log10(float(np.sqrt((x[k * n:(k + 1) * n] ** 2).mean())) + 1e-7)
    return dict(dur=dur, motion=mot, audio=audio, has_audio=has_audio)


def project_pacing(project, media):
    """-> dict(t=bin centres, score, color, flags=[(t0,t1,reason)], per_clip={id: mean score})"""
    L = project.length
    nb = max(1, int(math.ceil(L / BIN)))
    cuts = [c.start for c in project.clusters[1:]]
    score, parts = np.zeros(nb), []
    for k in range(nb):
        t = (k + 0.5) * BIN
        ci, off = project.locate(t)
        if ci is None:
            continue
        c = project.clusters[ci]
        m = media.get(c.take.path)
        if m is None:
            score[k] = 0.5
            parts.append((0.5, 0.5, 0.5))
            continue
        j = int((c.take.in_s + off) / BIN)
        j = min(j, len(m["motion"]) - 1)
        mot = 1 - math.exp(-float(m["motion"][max(0, j - 1):j + 2].mean()) / 1.6)
        win = m["audio"][max(0, j - 4):j + 5]
        if m["has_audio"] and not c.audio.mute:
            audio = 0.5 * float(win.mean() > -48) + 0.5 * min(1.0, float(win.std()) / 5.0)
        else:
            audio = 0.35
        near = sum(1 for x in cuts if abs(x - t) <= 4.0)
        cut = min(1.0, near / 2.0)
        score[k] = 0.45 * mot + 0.25 * audio + 0.30 * cut
        parts.append((mot, audio, cut))
    color = np.where(score < 0.30, 0, np.where(score < 0.50, 1, 2))      # 0 red, 1 yellow, 2 green
    flags, k = [], 0
    while k < nb:
        if color[k] == 0:
            e = k
            while e + 1 < nb and color[e + 1] == 0:
                e += 1
            if (e - k + 1) * BIN >= 3.0:
                mm = np.mean([p[0] for p in parts[k:e + 1]]) if parts else 0
                why = "almost no motion" if mm < 0.25 else "no cuts for a long stretch"
                flags.append((k * BIN, (e + 1) * BIN, why))
            k = e + 1
        else:
            k += 1
    per_clip = {c.id: float(score[int(c.start / BIN):max(int(c.start / BIN) + 1, int(c.end / BIN))].mean()) if nb else 0.0 for c in project.clusters}
    return dict(t=(np.arange(nb) + 0.5) * BIN, score=score, color=color, flags=flags, per_clip=per_clip)


def notes(pacing, fps=30):
    from .manifest import tc
    out = [f"{tc(a, fps)}-{tc(b, fps)} SLOW ({why}): add a cut, B-roll, zoom or tighten it." for a, b, why in pacing["flags"]]
    if len(pacing["score"]):
        out.insert(0, f"Average retention score {float(pacing['score'].mean()):.2f} (0 = static, 1 = very engaging); "
                      f"{int((pacing['color'] == 0).sum() * BIN)}s flagged red.")
    return out
