import warnings

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)


def angle(a, b, c):
    """Angle ABC en degrés, a/b/c de forme (..., 2)."""
    ba, bc = a - b, c - b
    cos = (ba * bc).sum(-1) / (np.linalg.norm(ba, axis=-1) * np.linalg.norm(bc, axis=-1) + 1e-9)
    return np.degrees(np.arccos(np.clip(cos, -1, 1)))


def smooth(x, k=3):
    if len(x) < k:
        return x
    kernel = np.ones(k) / k
    valid = ~np.isnan(x)
    num = np.convolve(np.where(valid, x, 0.0), kernel, mode="same")
    den = np.convolve(valid.astype(float), kernel, mode="same")
    return np.where(den > 0, num / np.maximum(den, 1e-9), np.nan)
