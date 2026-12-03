"""Small math helpers shared by the engine."""
import math
import numpy as np


def gaussian_smooth(x: np.ndarray, sigma: float) -> np.ndarray:
    """Smooth each column of x (n, k) with a Gaussian, edge-padded."""
    if sigma < 0.5 or len(x) < 3:
        return x.copy()
    r = int(math.ceil(sigma * 3))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    pad = np.pad(x, ((r, r), (0, 0)), mode="edge")
    return np.stack([np.convolve(pad[:, j], k, mode="valid") for j in range(x.shape[1])], axis=1)


def rot_matrix(a: float, s: float, t, c) -> np.ndarray:
    """2x3: p' = s*R(a)(p-c) + c + t   (image coords, y down)."""
    ca, sa = math.cos(a) * s, math.sin(a) * s
    return np.array([[ca, -sa, c[0] + t[0] - (ca * c[0] - sa * c[1])],
                     [sa, ca, c[1] + t[1] - (sa * c[0] + ca * c[1])]], dtype=np.float64)


def h3(M: np.ndarray) -> np.ndarray:
    return np.vstack([M, [0.0, 0.0, 1.0]])


def compose(S: np.ndarray, M: np.ndarray) -> np.ndarray:
    """2x3 affine: apply M first, then S."""
    return (h3(S) @ h3(M))[:2]
