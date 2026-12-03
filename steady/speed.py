"""Clip speed and speed ramps (retiming).

A clip plays at `speed` (0.1x - 8x) and can follow a ramp: a velocity curve over the clip's length, the "speed
curves" mobile editors sell as a premium. Slow parts are frame-blended on export so slow motion does not stutter;
a freeze holds a frame. Changing speed keeps the same piece of the source and changes how long the clip lasts on
the timeline, like any editor.

mapping() turns (output frames, speed, ramp) into a source frame position (float) for every output frame; preview,
export and the clip's sound all use it.
"""
import numpy as np

from . import i18n  # noqa: F401  (labels are translated where they are shown)


def _ss(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3 - 2 * x)


def _bump(u, a, b, soft=0.12):
    """1 inside [a, b], easing to 0 outside over `soft`."""
    return _ss((u - (a - soft)) / soft) * (1 - _ss((u - b) / soft))


RAMPS = {
    "none":      ("Constant", "The whole clip at one speed."),
    "speed_up":  ("Speed up", "Starts in slow motion and accelerates to fast."),
    "slow_down": ("Slow down", "Starts fast and lands in slow motion."),
    "bullet":    ("Bullet time", "Fast - a deep slow-motion moment in the middle - fast again."),
    "hero":      ("Hero moment", "Normal speed with a slow-motion beat in the middle."),
    "montage":   ("Montage", "Fast, a short real-time beat, fast again: the edit-style ramp."),
    "flash":     ("Flash in", "Bursts in very fast, then settles to normal speed."),
    "freeze":    ("Freeze frame", "Plays, holds a still in the middle, plays on."),
}
RAMP_KEYS = list(RAMPS)
SPEEDS = [0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 4.0]


def profile(ramp, u):
    """Relative velocity at normalized output time u (0..1)."""
    u = np.asarray(u, np.float64)
    if ramp == "speed_up":
        return 0.35 + 2.15 * _ss(u)
    if ramp == "slow_down":
        return 2.5 - 2.15 * _ss(u)
    if ramp == "bullet":
        return 2.4 - 2.2 * _bump(u, 0.38, 0.62, 0.14)
    if ramp == "hero":
        return 1.0 - 0.72 * _bump(u, 0.38, 0.62, 0.1)
    if ramp == "montage":
        return 3.0 - 2.0 * _bump(u, 0.42, 0.58, 0.08)
    if ramp == "flash":
        return 1.0 + 3.0 * (1 - _ss(u / 0.35))
    if ramp == "freeze":
        return 1.0 - _bump(u, 0.45, 0.62, 0.03)
    return np.ones_like(u)


def average(speed, ramp):
    u = (np.arange(2000) + 0.5) / 2000
    return float(speed) * float(profile(ramp, u).mean())


def is_plain(speed, ramp):
    return abs(float(speed) - 1.0) < 1e-6 and ramp in ("none", "", None)


def mapping(n_out, speed, ramp):
    """Float source-frame offset (from the clip's in-point) for each of n_out output frames."""
    n_out = max(1, int(n_out))
    v = float(speed) * profile(ramp, (np.arange(n_out) + 0.5) / n_out)
    return np.concatenate([[0.0], np.cumsum(v)[:-1]])


def out_length(src_len, speed, ramp):
    """Timeline length that plays `src_len` seconds of source at this speed/ramp."""
    return src_len / max(1e-6, average(speed, ramp))


def src_length(out_len, speed, ramp):
    return out_len * average(speed, ramp)


def remap_audio(buf, sr, fps, offsets, constant=None):
    """Retime sound to follow the frame mapping. constant speed keeps the pitch (atempo); a ramp changes pitch with
    speed like a real tape, and freezes go quiet."""
    from . import audio_fx as A
    n_out = len(offsets)
    out_n = int(round(n_out / fps * sr))
    if constant is not None:
        out = A.speed(buf, constant) if abs(constant - 1) > 1e-6 else buf
        if len(out) < out_n:
            out = np.concatenate([out, np.zeros((out_n - len(out), 2), np.float32)])
        return out[:out_n]
    tau = np.arange(out_n) / sr * fps                          # output time in frames
    src = np.interp(tau, np.arange(n_out), offsets) / fps * sr  # source sample position
    vel = np.gradient(src)
    out = np.stack([np.interp(src, np.arange(len(buf)), buf[:, c]) for c in range(2)], 1).astype(np.float32)
    g = np.clip(np.abs(vel) / 0.15, 0, 1).astype(np.float32)[:, None]    # held frames are silent, not a buzz
    return out * g
