"""Quality metrics (Liu et al. style) so improvements are measured, not guessed."""
import numpy as np
from .core import Stabilizer, gaussian_smooth


def _ratio(path1d):
    f = np.abs(np.fft.rfft(path1d - path1d.mean()))[1:]
    if len(f) < 8 or (f ** 2).sum() == 0:
        return 1.0
    return float((f[1:6] ** 2).sum() / (f[1:] ** 2).sum())   # share of energy in slow (2nd-6th) components


def stability_score(motion):
    """0..1, higher = smoother camera path. min(translation, rotation)."""
    t = 0.5 * (_ratio(motion[:, 0]) + _ratio(motion[:, 1]))
    return min(t, _ratio(motion[:, 2]))


def jitter_px(motion, fps):
    hf = motion[:, :2] - gaussian_smooth(motion[:, :2], max(1.0, 0.3 * fps))
    return float(np.sqrt((hf ** 2).sum(1).mean()))


def report(src: Stabilizer, out_path: str, plan) -> dict:
    o = Stabilizer(out_path)
    o.analyze()
    return dict(stability_before=stability_score(src.motion), stability_after=stability_score(o.motion),
                jitter_before=jitter_px(src.motion, src.fps), jitter_after=jitter_px(o.motion, o.fps),
                crop_ratio=float(np.mean(1.0 / plan.zoom ** 2)))
