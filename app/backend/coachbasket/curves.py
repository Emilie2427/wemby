"""Courbes d'angles d'un tir et comparaison à un geste de référence (alignement temporel DTW)."""
import json
from pathlib import Path

import numpy as np

from .config import L_AN, L_EL, L_HIP, L_KN, L_SH, L_WR, NOSE, R_AN, R_EL, R_HIP, R_KN, R_SH, R_WR
from .geometry import angle

N_POINTS = 50
CURVES = {
    "coude": "Angle du coude (°)",
    "genou": "Angle du genou (°)",
    "poignet": "Hauteur du poignet (troncs au-dessus du nez)",
}
REFERENCE_PATH = Path(__file__).with_name("reference_curves.json")


def _interp_nan(y):
    y = np.asarray(y, dtype=float)
    ok = ~np.isnan(y)
    if ok.sum() == 0:
        return None
    if ok.sum() == 1:
        return np.full_like(y, y[ok][0])
    x = np.arange(len(y))
    return np.interp(x, x[ok], y[ok])


def shot_curves(data, shot):
    """Courbes rééchantillonnées sur N_POINTS, du point bas du geste à la fin du tir."""
    xy = data["kp"][..., :2]
    sh, el, wr = (R_SH, R_EL, R_WR) if shot["side"] == "droite" else (L_SH, L_EL, L_WR)
    a, b = shot["start"], shot["end"] + 1
    seg = xy[a:b]
    mid_sh = (seg[:, L_SH] + seg[:, R_SH]) / 2
    mid_hip = (seg[:, L_HIP] + seg[:, R_HIP]) / 2
    torso = np.nanmedian(np.linalg.norm(mid_sh - mid_hip, axis=1))
    raw = {
        "coude": angle(seg[:, sh], seg[:, el], seg[:, wr]),
        "genou": np.nanmean(np.stack([angle(seg[:, L_HIP], seg[:, L_KN], seg[:, L_AN]),
                                      angle(seg[:, R_HIP], seg[:, R_KN], seg[:, R_AN])]), axis=0),
        "poignet": (seg[:, NOSE, 1] - seg[:, wr, 1]) / (torso if torso and torso > 0 else 1.0),
    }
    out = {}
    for k, y in raw.items():
        y = _interp_nan(y)
        if y is None or len(y) < 2:
            continue
        x_old = np.linspace(0, 1, len(y))
        out[k] = np.interp(np.linspace(0, 1, N_POINTS), x_old, y)
    return out


def dtw(a, b):
    """Distance DTW moyenne entre deux courbes 1D."""
    n, m = len(a), len(b)
    D = np.full((n + 1, m + 1), np.inf)
    D[0, 0] = 0
    for i in range(1, n + 1):
        for j in range(max(1, i - 10), min(m, i + 10) + 1):
            c = abs(a[i - 1] - b[j - 1])
            D[i, j] = c + min(D[i - 1, j], D[i, j - 1], D[i - 1, j - 1])
    return float(D[n, m] / (n + m))


_reference = None


def load_reference():
    global _reference
    if _reference is None:
        _reference = json.loads(REFERENCE_PATH.read_text(encoding="utf-8")) if REFERENCE_PATH.exists() else {}
    return _reference


def compare(curves, geste):
    """Écart à la référence du geste : distance DTW par courbe, et courbes de référence pour l'affichage."""
    ref = load_reference().get(geste)
    if not ref:
        return None
    result = {"distance": {}, "reference": {}}
    for k, y in curves.items():
        if k in ref:
            r = np.asarray(ref[k]["mean"])
            result["distance"][k] = round(dtw(np.asarray(y), r), 3)
            result["reference"][k] = [round(float(v), 3) for v in r]
    return result


def build_reference(curve_sets):
    """curve_sets : {geste: [curves, ...]} -> moyenne et écart-type par courbe."""
    ref = {}
    for geste, items in curve_sets.items():
        ref[geste] = {}
        for k in CURVES:
            arr = np.array([c[k] for c in items if k in c])
            if len(arr):
                ref[geste][k] = {"mean": [round(float(v), 3) for v in arr.mean(0)],
                                 "std": [round(float(v), 3) for v in arr.std(0)], "n": int(len(arr))}
    return ref
