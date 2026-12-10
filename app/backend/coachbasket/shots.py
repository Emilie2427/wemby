"""Détection des tirs dans une séquence de squelettes (repris de la pré-annotation)."""
import numpy as np

from .config import CONFIG, KEY_JOINTS, L_EL, L_HIP, L_SH, L_WR, NOSE, R_EL, R_HIP, R_SH, R_WR
from .geometry import angle, smooth


def detect_shots(data):
    kp, t, cuts = data["kp"], data["t"], data["cut"]
    n = len(t)
    if n < 10:
        return []
    xy = kp[..., :2]
    vis = kp[..., 2]
    valid = np.nanmean(np.where(np.isnan(vis[:, KEY_JOINTS]), 0, vis[:, KEY_JOINTS]), axis=1) >= CONFIG["min_visibility"]

    mid_sh = (xy[:, L_SH] + xy[:, R_SH]) / 2
    mid_hip = (xy[:, L_HIP] + xy[:, R_HIP]) / 2
    torso = np.linalg.norm(mid_sh - mid_hip, axis=1)
    nose_y = xy[:, NOSE, 1]
    hip_y = mid_hip[:, 1]
    dt = np.median(np.diff(t)) if n > 1 else 1 / 30
    cut_idx = np.where(cuts)[0]

    candidates = []
    for side, (sh, el, wr) in {"droite": (R_SH, R_EL, R_WR), "gauche": (L_SH, L_EL, L_WR)}.items():
        wy = smooth(xy[:, wr, 1])
        elbow = angle(xy[:, sh], xy[:, el], xy[:, wr])
        for i in range(1, n - 1):
            if not valid[i] or np.isnan(wy[i]) or np.isnan(torso[i]) or torso[i] < 1:
                continue
            # lâcher : poignet au plus haut localement, bras tendu, au-dessus de la tête
            if not (wy[i] <= wy[i - 1] and wy[i] <= wy[i + 1]):
                continue
            if elbow[i] < CONFIG["release_min_elbow"]:
                continue
            if wy[i] > nose_y[i] - CONFIG["release_above_nose"] * torso[i]:
                continue
            # remonter jusqu'au bas du geste (poignet sous les hanches), sans traverser un changement de plan
            prev_cut = cut_idx[cut_idx <= i]
            lo_limit = max(prev_cut[-1] if len(prev_cut) else 0,
                           i - int(CONFIG["max_rise_seconds"] / dt))
            j = i
            while j > lo_limit and valid[j] and not np.isnan(wy[j]) and wy[j] < hip_y[j]:
                j -= 1
            dip = max(j, lo_limit)
            if i - dip < 3:
                continue
            seg = elbow[dip:i]
            if np.all(np.isnan(seg)) or np.nanmin(seg) > CONFIG["set_max_elbow"]:
                continue
            set_pt = dip + int(np.nanargmin(seg))
            candidates.append({"rel": i, "dip": dip, "set": set_pt, "side": side,
                               "height": float(nose_y[i] - wy[i]) / torso[i]})

    # suppression des doublons : on garde le plus haut lâcher dans chaque fenêtre
    candidates.sort(key=lambda c: -c["height"])
    kept = []
    for c in candidates:
        if all(abs(t[c["rel"]] - t[k["rel"]]) >= CONFIG["min_gap_seconds"] for k in kept):
            kept.append(c)
    kept.sort(key=lambda c: c["rel"])

    shots = []
    for c in kept:
        rel, dip = c["rel"], c["dip"]
        rise = rel - dip
        start = max(0, dip - int(0.25 * rise) - 1)
        end = min(n - 1, rel + int(0.6 * rise) + 2)
        prev_cut = cut_idx[cut_idx <= dip]
        next_cut = cut_idx[cut_idx > rel]
        if len(prev_cut):
            start = max(start, prev_cut[-1])
        if len(next_cut):
            end = min(end, next_cut[0] - 1)
        win = slice(start, end + 1)
        valid_ratio = float(valid[win].mean())
        multi_ratio = float((data["npeople"][win] >= 2).mean())
        c.update(start=start, end=end, valid_ratio=valid_ratio, multi_ratio=multi_ratio)
        shots.append(c)
    return shots
