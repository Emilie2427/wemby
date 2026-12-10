#!/usr/bin/env python3
"""
Pré-annotation automatique des tirs de basket pour Label Studio.

Étapes :
  1. Extraction du squelette (MediaPipe Pose Landmarker) sur chaque vidéo de ./videos
     (résultat mis en cache dans annotation/cache, le script peut être relancé).
  2. Détection des tirs (bras qui se plie au-dessus des épaules puis s'étend au-dessus de la tête).
  3. Découpage de chaque tir en clip mp4 à 30 i/s (annotation/clips).
  4. Calcul des angles et pré-remplissage : geste, phases, erreurs probables.
  5. Export : tâches Label Studio (JSON), features (CSV), squelettes par clip (NPZ).

Les seuils (section CONFIG) sont provisoires : à ajuster après les premières validations.

Usage :
  python preannotate.py                      # toutes les vidéos
  python preannotate.py --limit 3            # test sur 3 vidéos
  python preannotate.py --parts 2            # tâches réparties en 2 fichiers (une par personne)
  python preannotate.py --workers 4          # 4 vidéos analysées en parallèle
"""
import argparse
import csv
import json
import math
import os
from multiprocessing import Pool
import re
import subprocess
import sys
import urllib.request
import uuid
import warnings
from pathlib import Path

import cv2
import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

# ----------------------------------------------------------------------------
# CONFIG (seuils provisoires)
# ----------------------------------------------------------------------------
CONFIG = {
    "analysis_max_side": 640,      # redimensionnement avant analyse (px)
    "stride": 2,                   # analyse 1 image sur N
    "cut_threshold": 0.55,         # corrélation d'histogramme sous laquelle on détecte un changement de plan
    "min_visibility": 0.5,         # visibilité minimale des articulations clés
    "release_min_elbow": 150,      # angle du coude minimal au lâcher (bras tendu), en degrés
    "release_above_nose": 0.10,    # poignet au-dessus du nez d'au moins x longueurs de tronc
    "set_max_elbow": 110,          # angle du coude maximal au point de chargement (bras plié)
    "max_rise_seconds": 6.0,       # durée maximale recherchée entre le bas du geste et le lâcher
    "min_gap_seconds": 1.0,        # écart minimal entre deux tirs
    "min_valid_ratio": 0.8,        # proportion minimale d'images avec squelette dans le clip
    "multi_person_ratio": 0.3,     # au-delà, le clip est signalé "plusieurs personnes"
    "clip_fps": 30,
    # Erreurs (pré-labels)
    "knee_min_flexion": 140,       # angle de genou minimal > seuil => flexion insuffisante
    "low_release": 0.35,           # poignet au lâcher moins haut que nez + x tronc => lâcher trop bas
    "follow_ratio": 0.3,           # bras tendu sur moins de x du début de l'accompagnement => pas d'accompagnement
    "balance_shift": 0.5,          # déplacement horizontal du bassin > x tronc => déséquilibre
    "frontal_shoulder_ratio": 0.5, # largeur d'épaules > x tronc => vue de face (coude mesurable)
    "elbow_out": 0.25,             # écart horizontal coude-poignet > x tronc => coude écarté
    "jump_height": 0.10,           # élévation des chevilles > x tronc => tir en suspension
    "runup_shift": 1.0,            # déplacement du bassin avant le geste > x tronc => course d'élan (double pas, finition)
    "min_torso_frame": 0.06,       # tronc < x hauteur d'image => joueur trop petit, inexploitable
}

MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
             "pose_landmarker_full/float16/latest/pose_landmarker_full.task")

# Indices MediaPipe Pose
NOSE = 0
L_SH, R_SH = 11, 12
L_EL, R_EL = 13, 14
L_WR, R_WR = 15, 16
L_HIP, R_HIP = 23, 24
L_KN, R_KN = 25, 26
L_AN, R_AN = 27, 28
KEY_JOINTS = [L_SH, R_SH, L_EL, R_EL, L_WR, R_WR, L_HIP, R_HIP, L_KN, R_KN, L_AN, R_AN]

GESTES = ["Tir en suspension", "Lancer franc", "Autre geste", "Inexploitable"]  # "Autre geste" : double pas, finition...
ERREURS = ["Coude écarté", "Flexion des genoux insuffisante", "Lâcher trop bas",
           "Déséquilibre à la réception", "Absence d'accompagnement"]
PHASES = ["Préparation", "Montée", "Lâcher", "Accompagnement"]


# ----------------------------------------------------------------------------
# Outils
# ----------------------------------------------------------------------------
def video_id(path: Path) -> str:
    m = re.search(r"\[([A-Za-z0-9_-]{11})\]", path.name)
    return m.group(1) if m else re.sub(r"[^A-Za-z0-9_-]", "_", path.stem)[:40]


def angle(a, b, c):
    """Angle ABC en degrés, a/b/c de forme (..., 2)."""
    ba, bc = a - b, c - b
    cos = (ba * bc).sum(-1) / (np.linalg.norm(ba, axis=-1) * np.linalg.norm(bc, axis=-1) + 1e-9)
    return np.degrees(np.arccos(np.clip(cos, -1, 1)))


def ensure_model(path: Path):
    if path.exists():
        return
    print(f"Téléchargement du modèle de pose -> {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    urllib.request.urlretrieve(MODEL_URL, path)


# ----------------------------------------------------------------------------
# 1. Extraction du squelette
# ----------------------------------------------------------------------------
def extract_poses(video: Path, model_path: Path, cache: Path):
    if cache.exists():
        d = np.load(cache)
        return {k: d[k] for k in d.files}

    import mediapipe as mp
    from mediapipe.tasks import python as mpp
    from mediapipe.tasks.python import vision

    opts = vision.PoseLandmarkerOptions(
        base_options=mpp.BaseOptions(model_asset_path=str(model_path)),
        running_mode=vision.RunningMode.VIDEO,
        num_poses=2,
    )
    cap = cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    n_total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    kps, times, npeople, cuts = [], [], [], []
    prev_hist = None
    idx = 0
    with vision.PoseLandmarker.create_from_options(opts) as lm:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            if idx % CONFIG["stride"]:
                idx += 1
                continue
            h, w = frame.shape[:2]
            s = CONFIG["analysis_max_side"] / max(h, w)
            if s < 1:
                frame = cv2.resize(frame, (int(w * s), int(h * s)))
            h, w = frame.shape[:2]

            # changement de plan
            hsv = cv2.cvtColor(cv2.resize(frame, (160, 90)), cv2.COLOR_BGR2HSV)
            hist = cv2.calcHist([hsv], [0, 1], None, [32, 32], [0, 180, 0, 256])
            cv2.normalize(hist, hist)
            cut = prev_hist is not None and cv2.compareHist(prev_hist, hist, cv2.HISTCMP_CORREL) < CONFIG["cut_threshold"]
            prev_hist = hist

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            t_ms = int(idx * 1000 / fps)
            res = lm.detect_for_video(image, t_ms)

            kp = np.full((33, 3), np.nan, dtype=np.float32)
            poses = res.pose_landmarks or []
            if poses:
                # personne principale = plus grande boîte englobante
                def area(p):
                    xs = [q.x for q in p]; ys = [q.y for q in p]
                    return (max(xs) - min(xs)) * (max(ys) - min(ys))
                main = max(poses, key=area)
                kp = np.array([[q.x * w, q.y * h, q.visibility if q.visibility is not None else 1.0] for q in main],
                              dtype=np.float32)
            kps.append(kp)
            times.append(idx / fps)
            npeople.append(len(poses))
            cuts.append(cut)
            idx += 1
            if n_total and idx % 3000 < CONFIG["stride"]:
                print(f"    {idx}/{n_total} images")
    cap.release()
    data = {
        "kp": np.stack(kps) if kps else np.zeros((0, 33, 3), np.float32),
        "t": np.array(times, dtype=np.float32),
        "npeople": np.array(npeople, dtype=np.int8),
        "cut": np.array(cuts, dtype=bool),
        "fps": np.float32(fps),
    }
    cache.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache.with_name(f"{cache.stem}.{os.getpid()}.tmp.npz")
    np.savez_compressed(tmp, **data)
    os.replace(tmp, cache)  # écriture atomique : pas de cache corrompu si le script est interrompu
    return data


def _extract_worker(job):
    """Extraction d'une vidéo dans un processus séparé (option --workers)."""
    video, model_path, cache = job
    try:
        extract_poses(Path(video), Path(model_path), Path(cache))
        return video, None
    except Exception as e:
        return video, str(e)


# ----------------------------------------------------------------------------
# 2. Détection des tirs
# ----------------------------------------------------------------------------
def smooth(x, k=3):
    if len(x) < k:
        return x
    out = x.copy()
    kernel = np.ones(k) / k
    valid = ~np.isnan(x)
    xf = np.where(valid, x, 0.0)
    num = np.convolve(xf, kernel, mode="same")
    den = np.convolve(valid.astype(float), kernel, mode="same")
    out = np.where(den > 0, num / np.maximum(den, 1e-9), np.nan)
    return out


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


# ----------------------------------------------------------------------------
# 3. Features et pré-labels
# ----------------------------------------------------------------------------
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
    fol = slice(rel, rel + max(2, (end - rel) // 3) + 1)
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


# ----------------------------------------------------------------------------
# 4. Découpage et export
# ----------------------------------------------------------------------------
def cut_clip(video: Path, t0: float, t1: float, out: Path):
    if out.exists():
        return
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-loglevel", "error", "-y", "-ss", f"{t0:.3f}", "-i", str(video),
           "-t", f"{t1 - t0:.3f}", "-r", str(CONFIG["clip_fps"]), "-an",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", str(out)]
    subprocess.run(cmd, check=True)


def ls_task(clip_rel: str, meta: dict, phases: list, geste: str, errors: list, score: float, duration: float):
    fps = CONFIG["clip_fps"]
    n_frames = max(1, int(round(duration * fps)))
    result = [{"id": uuid.uuid4().hex[:10], "from_name": "geste", "to_name": "video",
               "type": "choices", "value": {"choices": [geste]}}]
    if errors:
        result.append({"id": uuid.uuid4().hex[:10], "from_name": "erreurs", "to_name": "video",
                       "type": "choices", "value": {"choices": errors}})
    next_start = 1
    for name, a, b in phases:
        fa = max(next_start, int(round(a * fps)) + 1)
        fb = min(n_frames, int(round(b * fps)))
        if name == phases[-1][0]:
            fb = n_frames
        next_start = fb + 1
        if fb >= fa:
            result.append({"id": uuid.uuid4().hex[:10], "from_name": "phases", "to_name": "video",
                           "type": "timelinelabels",
                           "value": {"ranges": [{"start": fa, "end": fb}], "timelinelabels": [name]}})
    return {"data": {"video": f"/data/local-files/?d={clip_rel}", **meta},
            "predictions": [{"model_version": "preannotation-v1", "score": round(score, 3), "result": result}]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--videos", default="videos")
    ap.add_argument("--out", default="annotation")
    ap.add_argument("--root", default=".", help="dossier racine servi par Label Studio")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--parts", type=int, default=1)
    ap.add_argument("--workers", type=int, default=1, help="nombre de vidéos analysées en parallèle")
    args = ap.parse_args()

    if subprocess.run(["ffmpeg", "-version"], capture_output=True).returncode != 0:
        sys.exit("ffmpeg introuvable")
    root = Path(args.root).resolve()
    out = Path(args.out).resolve()
    model = out / "models" / "pose_landmarker_full.task"
    ensure_model(model)

    videos = sorted(Path(args.videos).rglob("*.mp4"))
    if args.limit:
        videos = videos[:args.limit]
    print(f"{len(videos)} vidéos à traiter")

    # Extraction des squelettes en parallèle (la partie longue), une vidéo par processus
    if args.workers > 1:
        jobs = [(str(v), str(model), str(out / "cache" / f"{video_id(v)}.npz")) for v in videos
                if not (out / "cache" / f"{video_id(v)}.npz").exists()]
        print(f"Extraction des squelettes : {len(jobs)} vidéos restantes, {args.workers} en parallèle")
        with Pool(args.workers) as pool:
            for k, (video, err) in enumerate(pool.imap_unordered(_extract_worker, jobs), 1):
                print(f"  [{k}/{len(jobs)}] {'ERREUR ' + err if err else 'ok'} : {Path(video).name}", flush=True)

    tasks_by_video, rows, rejected = {}, [], []
    for k, v in enumerate(videos, 1):
        vid = video_id(v)
        print(f"[{k}/{len(videos)}] {v.name}")
        try:
            data = extract_poses(v, model, out / "cache" / f"{vid}.npz")
        except Exception as e:  # vidéo illisible
            print(f"    erreur : {e}")
            rejected.append((v.name, f"erreur : {e}"))
            continue
        cap = cv2.VideoCapture(str(v))
        vw, vh = cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
        cap.release()
        frame_h = vh * min(1.0, CONFIG["analysis_max_side"] / max(vw, vh, 1))
        shots = detect_shots(data)
        print(f"    {len(shots)} tir(s) détecté(s)")
        t = data["t"]
        used = set()
        for s in shots:
            t0 = float(t[s["start"]])
            name = f"{vid}_{int(round(t0 * 10)):06d}"  # nom lié à l'instant du tir (stable entre deux exécutions)
            for suffix in "bcdefghij":  # deux tirs peuvent démarrer au même changement de plan
                if name not in used:
                    break
                name = f"{name[:len(vid) + 7]}{suffix}"
            used.add(name)
            t1 = float(t[s["end"]]) + 1.0 / float(data["fps"])
            if t1 - t0 < 0.3:
                rejected.append((name, "clip trop court"))
                continue
            f, geste, errors = features_and_labels(data, s, frame_h)
            clip = out / "clips" / f"{name}.mp4"
            cut_clip(v, t0, t1, clip)
            sl = slice(s["start"], s["end"] + 1)
            (out / "poses").mkdir(parents=True, exist_ok=True)
            np.savez_compressed(out / "poses" / f"{name}.npz", kp=data["kp"][sl], t=t[sl] - t0)
            tr = lambda i: float(t[i]) - t0
            phases = [("Préparation", 0.0, tr(s["dip"])),
                      ("Montée", tr(s["dip"]), tr(max(s["dip"], s["rel"] - 1))),
                      ("Lâcher", tr(max(s["dip"], s["rel"] - 1)), tr(min(s["end"], s["rel"] + 1))),
                      ("Accompagnement", tr(min(s["end"], s["rel"] + 1)), t1 - t0)]
            flags = []
            if s["multi_ratio"] > CONFIG["multi_person_ratio"]:
                flags.append("plusieurs personnes")
            if s["valid_ratio"] < CONFIG["min_valid_ratio"]:
                flags.append("squelette incomplet")
            if f["tronc_hauteur_image"] < CONFIG["min_torso_frame"]:
                flags.append("joueur trop petit")
            meta = {"clip": name, "source": v.name, "debut_s": round(t0, 2), "fin_s": round(t1, 2),
                    "alertes": ", ".join(flags) or "aucune"}
            tasks_by_video.setdefault(vid, []).append(
                ls_task(clip.relative_to(root).as_posix(), meta, phases, geste, errors, s["valid_ratio"], t1 - t0))
            rows.append({"clip": name, "source": v.name, "debut_s": round(t0, 2), "fin_s": round(t1, 2),
                         "geste_propose": geste, "erreurs_proposees": "; ".join(errors),
                         "alertes": meta["alertes"], "ratio_squelette": round(s["valid_ratio"], 3), **f})

    # Export
    out.mkdir(parents=True, exist_ok=True)
    if rows:
        with open(out / "features.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    def priority(task):  # tirs exploitables sans alerte en premier
        geste = task["predictions"][0]["result"][0]["value"]["choices"][0]
        return (geste in ("Inexploitable", "Autre geste"), task["data"]["alertes"] != "aucune")
    groups = list(tasks_by_video.values())
    parts = max(1, args.parts)
    buckets = [[] for _ in range(parts)]
    for g in sorted(groups, key=len, reverse=True):  # équilibre le nombre de clips par personne
        min(buckets, key=len).extend(g)
    for p, b in enumerate(buckets, 1):
        fn = out / ("labelstudio_tasks.json" if parts == 1 else f"labelstudio_tasks_part{p}.json")
        b.sort(key=priority)
        fn.write_text(json.dumps(b, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{fn.name} : {len(b)} clips")
    if rejected:
        with open(out / "rejets.csv", "w", newline="", encoding="utf-8") as fh:
            csv.writer(fh).writerows([("element", "raison"), *rejected])
    print(f"Terminé : {len(rows)} clips dans {out / 'clips'}")


if __name__ == "__main__":
    main()