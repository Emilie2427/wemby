"""Mesures par tir et diagnostic par règles (repris de la pré-annotation)."""
import numpy as np

from .config import CONFIG, L_AN, L_EL, L_HIP, L_KN, L_SH, L_WR, NOSE, R_AN, R_EL, R_HIP, R_KN, R_SH, R_WR
from .geometry import angle


def features_and_labels(data, s, frame_h):
    xy = data["kp"][..., :2]
    t = data["t"]
    sh, el, wr = (R_SH, R_EL, R_WR) if s["side"] == "droite" else (L_SH, L_EL, L_WR)
    start, dip, set_pt, rel, end = s["start"], s["dip"], s["set"], s["rel"], s["end"]
    mid_sh = (xy[:, L_SH] + xy[:, R_SH]) / 2
    mid_hip = (xy[:, L_HIP] + xy[:, R_HIP]) / 2
    torso = float(np.nanmedian(np.linalg.norm(mid_sh - mid_hip, axis=1)[start:end + 1]))
    elbow = angle(xy[:, sh], xy[:, el], xy[:, wr])
    knee_l = angle(xy[:, L_HIP], xy[:, L_KN], xy[:, L_AN])
    knee_r = angle(xy[:, R_HIP], xy[:, R_KN], xy[:, R_AN])
    knee = np.nanmean(np.stack([knee_l, knee_r]), axis=0)
    ankle_y = np.nanmean(xy[:, [L_AN, R_AN], 1], axis=1)

    f = {
        "cote_tir": s["side"],
        "duree_montee_s": round(float(t[rel] - t[dip]), 3),
        "coude_min_chargement": round(float(elbow[set_pt]), 1),
        "coude_lacher": round(float(elbow[rel]), 1),
        "genou_min_montee": round(float(np.nanmin(knee[dip:rel + 1])), 1),
        "hauteur_lacher_tronc": round(s["height"], 3),
        "largeur_epaules_tronc": round(float(np.linalg.norm(xy[set_pt, L_SH] - xy[set_pt, R_SH]) / torso), 3),
        "ecart_coude_poignet_tronc": round(float(abs(xy[set_pt, el, 0] - xy[set_pt, wr, 0]) / torso), 3),
        "elan_bassin_tronc": round(float(abs(mid_hip[dip, 0] - mid_hip[start, 0]) / torso), 3),
        "deplacement_reception_tronc": round(float(abs(mid_hip[end, 0] - mid_hip[rel, 0]) / torso), 3),
        "tronc_hauteur_image": round(torso / frame_h, 3),
    }
    base_ankle = np.nanmedian(ankle_y[start:dip + 1]) if dip > start else ankle_y[dip]
    f["saut_tronc"] = round(float((base_ankle - np.nanmin(ankle_y[dip:end + 1])) / torso), 3)
    # accompagnement : bras tendu au-dessus de la tête pendant les 0,3 s qui suivent le lâcher
    dt = float(np.median(np.diff(t))) if len(t) > 1 else 1 / 30
    fol = slice(rel, min(end, rel + max(2, int(round(0.3 / dt)))) + 1)
    nose_y = xy[:, NOSE, 1]
    extended = (elbow[fol] > CONFIG["release_min_elbow"]) & (xy[fol, wr, 1] < nose_y[fol])
    f["accompagnement_ratio"] = round(float(np.nanmean(extended)), 3)

    errors = []
    frontal = f["largeur_epaules_tronc"] > CONFIG["frontal_shoulder_ratio"]
    if frontal and f["ecart_coude_poignet_tronc"] > CONFIG["elbow_out"]:
        errors.append("Coude écarté")
    if f["genou_min_montee"] > CONFIG["knee_min_flexion"]:
        errors.append("Flexion des genoux insuffisante")
    if f["hauteur_lacher_tronc"] < CONFIG["low_release"]:
        errors.append("Lâcher trop bas")
    if f["deplacement_reception_tronc"] > CONFIG["balance_shift"]:
        errors.append("Déséquilibre à la réception")
    if f["accompagnement_ratio"] < CONFIG["follow_ratio"]:
        errors.append("Absence d'accompagnement")

    if s["valid_ratio"] < CONFIG["min_valid_ratio"] or f["tronc_hauteur_image"] < CONFIG["min_torso_frame"]:
        geste = "Inexploitable"
    elif f["elan_bassin_tronc"] > CONFIG["runup_shift"]:
        geste = "Autre geste"
        errors = [e for e in errors if e != "Déséquilibre à la réception"]
    elif f["saut_tronc"] > CONFIG["jump_height"]:
        geste = "Tir en suspension"
    else:
        geste = "Lancer franc"
    return f, geste, errors
