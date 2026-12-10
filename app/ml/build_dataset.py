#!/usr/bin/env python3
"""Construit le jeu d'entraînement à partir des annotations.

Sources (cumulables) :
  --exports      exports JSON de Label Studio (annotations humaines)
  --app          export des validations de l'application (GET /api/feedback/export)
  --synthetic    tirs synthétiques du simulateur (simulator/simulate.py augment)
  --prelabels    pré-labels du script de pré-annotation (pour tester la chaîne avant la fin de l'annotation)

Les mesures sont recalculées à partir des squelettes avec le même code que l'application, pour que
modèle et application voient exactement les mêmes données. Sorties dans data/ :
  dataset.csv          une ligne par tir : mesures, geste, erreurs (0/1), résultat, origine, groupe (vidéo source)
  sequences.npz        séquences de squelettes pour le modèle séquentiel
  accord_annotateurs.json  accord entre annotateurs sur les clips annotés deux fois (kappa de Cohen)
"""
import argparse
import csv
import json
from pathlib import Path

import numpy as np
from coachbasket.features import features_and_labels
from coachbasket.sequence import sequence_features
from coachbasket.shots import detect_shots
from common import ERR_COLS, ERREURS, FEATURES, TIRS, load_ls_exports


def clip_poses(npz):
    d = np.load(npz)
    kp, t = d["kp"], d["t"]
    return {"kp": kp, "t": t, "npeople": np.ones(len(kp), np.int8), "cut": np.zeros(len(kp), bool), "fps": 30.0}


def recompute(data, frame_h, fallback):
    """Mesures recalculées ; si la détection échoue sur le clip, on garde celles de features.csv."""
    shots = detect_shots(data)
    if shots:
        s = max(shots, key=lambda s: s["end"] - s["start"])
        f, _, _ = features_and_labels(data, s, frame_h)
        f.pop("cote_tir", None)
        if fallback and fallback.get("tronc_hauteur_image"):
            f["tronc_hauteur_image"] = float(fallback["tronc_hauteur_image"])
        return f, data["kp"][s["start"]:s["end"] + 1]
    if fallback:
        return {k: float(fallback[k]) for k in FEATURES if fallback.get(k) not in (None, "", "nan")}, data["kp"]
    return None, None


def kappa(a, b):
    a, b = np.asarray(a), np.asarray(b)
    labels = sorted(set(a) | set(b))
    if len(a) == 0 or len(labels) < 2:
        return None
    po = np.mean(a == b)
    pe = sum(np.mean(a == lab) * np.mean(b == lab) for lab in labels)
    return round(float((po - pe) / (1 - pe)), 3) if pe < 1 else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--annotation", default="../annotation", help="dossier annotation/ de la pré-annotation")
    ap.add_argument("--exports", nargs="*", default=[])
    ap.add_argument("--app", nargs="*", default=[])
    ap.add_argument("--synthetic", default=None)
    ap.add_argument("--prelabels", action="store_true")
    ap.add_argument("--out", default="data")
    a = ap.parse_args()
    ann, out = Path(a.annotation), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    feats = {}
    if (ann / "features.csv").exists():
        feats = {r["clip"]: r for r in csv.DictReader(open(ann / "features.csv", encoding="utf-8"))}

    labels = load_ls_exports(a.exports)
    rows, seqs, seq_y, seq_g = [], [], [], []
    agreement = {"geste": ([], []), **{e: ([], []) for e in ERREURS}, "resultat": ([], [])}

    def add(clip, lab, origine, groupe, f, seq):
        row = {"clip": clip, "origine": origine, "groupe": groupe, "geste": lab["geste"],
               "resultat": lab.get("resultat") or ""}
        for e in ERREURS:
            row[ERR_COLS[e]] = int(e in lab.get("erreurs", []))
        row.update({k: f.get(k, "") for k in FEATURES})
        rows.append(row)
        if seq is not None and len(seq) >= 4:
            seqs.append(sequence_features(seq))
            seq_y.append(lab["geste"])
            seq_g.append(groupe)

    # 1. annotations humaines (et accord entre annotateurs)
    for clip, labs in labels.items():
        if len(labs) >= 2:
            x, y = labs[0], labs[1]
            agreement["geste"][0].append(x["geste"]); agreement["geste"][1].append(y["geste"])
            agreement["resultat"][0].append(x["resultat"] or "-"); agreement["resultat"][1].append(y["resultat"] or "-")
            if x["geste"] in TIRS and y["geste"] in TIRS:
                for e in ERREURS:
                    agreement[e][0].append(int(e in x["erreurs"])); agreement[e][1].append(int(e in y["erreurs"]))
        npz = ann / "poses" / f"{clip}.npz"
        if not npz.exists():
            continue
        fb = feats.get(clip)
        f, seq = recompute(clip_poses(npz), 360.0, fb)
        if f:
            add(clip, labs[0], "annotation", clip.rsplit("_", 1)[0], f, seq)

    # 2. pré-labels (test de la chaîne uniquement)
    if a.prelabels:
        for clip, r in feats.items():
            if clip in labels:
                continue
            npz = ann / "poses" / f"{clip}.npz"
            if not npz.exists():
                continue
            f, seq = recompute(clip_poses(npz), 360.0, r)
            if f:
                lab = {"geste": r["geste_propose"], "erreurs": [e for e in r["erreurs_proposees"].split("; ") if e]}
                add(clip, lab, "prelabel", clip.rsplit("_", 1)[0], f, seq)

    # 3. validations faites dans l'application
    for p in a.app:
        for v in json.loads(Path(p).read_text(encoding="utf-8")):
            add(f"app_{v['shot_id']}", v, "application", f"app_video_{v['video_id']}", v["mesures"], None)

    # 4. tirs synthétiques
    if a.synthetic:
        sd = Path(a.synthetic)
        for lab in json.loads((sd / "labels.json").read_text(encoding="utf-8")):
            d = np.load(sd / "poses" / f"{lab['clip']}.npz")
            data = {"kp": d["kp"], "t": d["t"], "npeople": np.ones(len(d["kp"]), np.int8), "cut": np.zeros(len(d["kp"]), bool), "fps": 30.0}
            f, seq = recompute(data, 360.0, None)
            if f:
                add(lab["clip"], lab, "synthetique", "synthetique_" + str(int(lab["clip"][-5:]) // 50), f, seq)

    if not rows:
        raise SystemExit("Aucune donnée : fournir --exports, --app, --synthetic ou --prelabels")
    with open(out / "dataset.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    if seqs:
        np.savez_compressed(out / "sequences.npz", X=np.stack(seqs), y=np.array(seq_y), groupe=np.array(seq_g))
    acc = {k: {"n": len(v[0]), "kappa": kappa(*v), "accord": round(float(np.mean(np.array(v[0]) == np.array(v[1]))), 3) if v[0] else None}
           for k, v in agreement.items()}
    (out / "accord_annotateurs.json").write_text(json.dumps(acc, ensure_ascii=False, indent=1), encoding="utf-8")
    from collections import Counter
    print(f"{len(rows)} tirs ({dict(Counter(r['origine'] for r in rows))}), {len(seqs)} séquences")
    print("Gestes :", dict(Counter(r["geste"] for r in rows)))
    print("Accord entre annotateurs :", {k: v["kappa"] for k, v in acc.items() if v["n"]})


if __name__ == "__main__":
    main()
