"""Analyse complète d'une séquence de squelettes : tirs, phases, mesures, diagnostic, comparaison."""
import numpy as np

from .config import CONFIG, CORRECTIONS, DRAW_JOINTS
from .curves import compare, shot_curves
from .diagnosis import Diagnoser
from .features import features_and_labels
from .shots import detect_shots

KEY_ANGLES = {
    "coude_min_chargement": "Coude au chargement (°)",
    "coude_lacher": "Coude au lâcher (°)",
    "genou_min_montee": "Flexion maximale des genoux (°)",
    "hauteur_lacher_tronc": "Hauteur du lâcher (troncs au-dessus du nez)",
    "duree_montee_s": "Durée de la montée (s)",
}


def _clean(v):
    if isinstance(v, (np.floating, float)):
        return None if not np.isfinite(v) else round(float(v), 3)
    if isinstance(v, np.integer):
        return int(v)
    return v


def score_shot(geste, errors):
    if geste not in ("Tir en suspension", "Lancer franc"):
        return None
    penalty = sum(CORRECTIONS[e["label"]]["poids"] * e["probabilite"] for e in errors if e["detectee"])
    return int(round(max(0.0, 100.0 - penalty)))


def analyze(data, diagnoser: Diagnoser = None):
    diagnoser = diagnoser or Diagnoser()
    t = data["t"]
    frame_h = float(data.get("height") or 360)
    shots = []
    for n, s in enumerate(detect_shots(data), 1):
        f, rule_geste, rule_errors = features_and_labels(data, s, frame_h)
        seq = data["kp"][s["start"]:s["end"] + 1]
        geste, geste_proba, errors, version = diagnoser.predict(f, rule_geste, rule_errors, s["valid_ratio"], seq)
        tt = lambda i: float(t[min(max(i, 0), len(t) - 1)])
        t_end = tt(s["end"]) + float(np.median(np.diff(t))) if len(t) > 1 else tt(s["end"])
        phases = [
            {"phase": "Préparation", "debut": tt(s["start"]), "fin": tt(s["dip"])},
            {"phase": "Montée", "debut": tt(s["dip"]), "fin": tt(max(s["dip"], s["rel"] - 1))},
            {"phase": "Lâcher", "debut": tt(max(s["dip"], s["rel"] - 1)), "fin": tt(min(s["end"], s["rel"] + 1))},
            {"phase": "Accompagnement", "debut": tt(min(s["end"], s["rel"] + 1)), "fin": t_end},
        ]
        for e in errors:
            c = CORRECTIONS[e["label"]]
            ph = next(p for p in phases if p["phase"] == c["phase"])
            e.update(correction=c["texte"], instant=round((ph["debut"] + ph["fin"]) / 2, 3), phase=c["phase"])
        errors.sort(key=lambda e: -e["probabilite"])
        alerts = []
        if s["multi_ratio"] > CONFIG["multi_person_ratio"]:
            alerts.append("Plusieurs personnes dans le champ")
        if s["valid_ratio"] < CONFIG["min_valid_ratio"]:
            alerts.append("Squelette incomplet")
        if f["tronc_hauteur_image"] < CONFIG["min_torso_frame"]:
            alerts.append("Joueur trop petit dans l'image")
        curves = shot_curves(data, s)
        comparison = compare(curves, geste) if geste in ("Tir en suspension", "Lancer franc") else None
        shots.append({
            "index": n,
            "debut": tt(s["start"]),
            "fin": t_end,
            "lacher": tt(s["rel"]),
            "cote": s["side"],
            "geste": geste,
            "geste_probabilites": geste_proba,
            "erreurs": errors,
            "note": score_shot(geste, errors),
            "phases": [{k: _clean(v) for k, v in p.items()} for p in phases],
            "mesures": {k: _clean(v) for k, v in f.items()},
            "angles_cles": {KEY_ANGLES[k]: _clean(f[k]) for k in KEY_ANGLES},
            "courbes": {k: [round(float(v), 3) for v in y] for k, y in curves.items()},
            "comparaison": comparison,
            "alertes": alerts,
            "ratio_squelette": round(s["valid_ratio"], 3),
            "version_modele": version,
        })
    return shots


def overlay(data, max_fps=15):
    """Squelette normalisé (0-1) pour le tracé côté navigateur."""
    t = data["t"]
    if len(t) == 0:
        return {"t": [], "points": [], "joints": DRAW_JOINTS}
    step = max(1, int(round((1 / max(float(np.median(np.diff(t))) if len(t) > 1 else 1 / 30, 1e-3)) / max_fps)))
    w, h = float(data.get("width") or 1), float(data.get("height") or 1)
    frames = []
    for i in range(0, len(t), step):
        kp = data["kp"][i, DRAW_JOINTS]
        frames.append([None if not np.isfinite(p[0]) else [round(float(p[0]) / w, 4), round(float(p[1]) / h, 4),
                                                          round(float(p[2]), 2)] for p in kp])
    return {"t": [round(float(x), 3) for x in t[::step]], "points": frames, "joints": DRAW_JOINTS}
