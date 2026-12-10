#!/usr/bin/env python3
"""Modèle de deep learning : GRU bidirectionnel sur la séquence de squelettes d'un tir (reconnaissance du geste).

Entrée : data/sequences.npz (build_dataset.py). Découpage par vidéo source, comme le modèle classique.
Sortie : <models>/sequence.pt, chargé par l'API à côté de diagnostic.joblib, et metrics_sequence.json.

  python train_sequence.py --data data/sequences.npz --epochs 40
"""
import argparse
import json
from datetime import datetime
from pathlib import Path

import numpy as np
import torch
from coachbasket.sequence import build_network
from common import mlflow_run
from sklearn.metrics import classification_report, f1_score
from sklearn.model_selection import GroupShuffleSplit


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default="data/sequences.npz")
    ap.add_argument("--models", default="../data/models")
    ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--batch", type=int, default=64)
    ap.add_argument("--lr", type=float, default=2e-3)
    ap.add_argument("--hidden", type=int, default=64)
    ap.add_argument("--test-size", type=float, default=0.25)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--patience", type=int, default=15)
    ap.add_argument("--version", default=None)
    ap.add_argument("--force", action="store_true", help="installer le modèle même s'il fait moins bien que le modèle classique")
    a = ap.parse_args()
    torch.manual_seed(a.seed)
    np.random.seed(a.seed)

    d = np.load(a.data, allow_pickle=True)
    X, y, g = d["X"].astype(np.float32), d["y"], d["groupe"]
    classes = sorted(set(y.tolist()))
    yi = np.array([classes.index(v) for v in y])
    tr, te = next(GroupShuffleSplit(1, test_size=a.test_size, random_state=a.seed).split(X, yi, g))
    # validation interne (arrêt précoce) prise dans l'entraînement, toujours par vidéo
    tr2, va = next(GroupShuffleSplit(1, test_size=0.15, random_state=a.seed + 1).split(X[tr], yi[tr], g[tr]))
    tr, va = tr[tr2], tr[va]
    mean = X[tr].reshape(-1, X.shape[2]).mean(0)
    std = X[tr].reshape(-1, X.shape[2]).std(0) + 1e-6
    norm = lambda z: torch.from_numpy((z - mean) / std)  # noqa: E731

    Xtr, Xva, Xte = norm(X[tr]), norm(X[va]), norm(X[te])
    ytr = torch.from_numpy(yi[tr])
    counts = np.bincount(yi[tr], minlength=len(classes)).astype(np.float32)
    weights = torch.from_numpy(counts.sum() / np.maximum(counts, 1) / len(classes))
    net = build_network(len(classes), a.hidden)
    opt = torch.optim.AdamW(net.parameters(), lr=a.lr, weight_decay=1e-4)
    loss_fn = torch.nn.CrossEntropyLoss(weight=weights)
    version = a.version or f"gru-{datetime.now():%Y%m%d-%H%M}"

    def evaluate(Xs, ys):
        net.eval()
        with torch.no_grad():
            p = net(Xs).argmax(1).numpy()
        net.train()
        return p, f1_score(ys, p, average="macro")

    best, best_state, patience = -1, None, 0
    with mlflow_run(version) as run:
        for ep in range(a.epochs):
            perm = torch.randperm(len(Xtr))
            tot = 0.0
            for i in range(0, len(perm), a.batch):
                b = perm[i:i + a.batch]
                xb = Xtr[b] + 0.02 * torch.randn_like(Xtr[b])  # légère augmentation par bruit
                loss = loss_fn(net(xb), ytr[b])
                opt.zero_grad()
                loss.backward()
                opt.step()
                tot += float(loss) * len(b)
            _, f1v = evaluate(Xva, yi[va])
            print(f"époque {ep + 1:3d}  perte {tot / len(Xtr):.3f}  F1 validation {f1v:.3f}")
            if run is not None:
                import mlflow
                mlflow.log_metrics({"perte": tot / len(Xtr), "f1_validation": f1v}, step=ep)
            if f1v > best:
                best, best_state, patience = f1v, {k: v.clone() for k, v in net.state_dict().items()}, 0
            else:
                patience += 1
                if patience >= a.patience:
                    print("Arrêt précoce")
                    break
        net.load_state_dict(best_state)
        pred, f1t = evaluate(Xte, yi[te])
        print(classification_report(yi[te], pred, labels=range(len(classes)), target_names=classes, zero_division=0))
        metrics = {"version": version, "n_train": int(len(tr)), "n_val": int(len(va)), "n_test": int(len(te)),
                   "f1_macro_test": round(float(f1t), 3), "f1_macro_validation": round(float(best), 3),
                   "rapport": classification_report(yi[te], pred, labels=range(len(classes)), target_names=classes,
                                                    output_dict=True, zero_division=0)}
        out = Path(a.models)
        out.mkdir(parents=True, exist_ok=True)
        # l'API utilise sequence.pt pour le geste à la place du modèle classique : on ne l'installe que s'il fait mieux
        name = "sequence.pt"
        base = out / "metrics_baseline.json"
        if base.exists() and not a.force:
            f1_base = json.loads(base.read_text(encoding="utf-8"))["geste"]["f1_macro"]
            metrics["f1_macro_modele_classique"] = f1_base
            if f1t < f1_base:
                name = "sequence_candidat.pt"
                (out / "sequence.pt").unlink(missing_ok=True)
                print(f"F1 {f1t:.3f} < modèle classique {f1_base:.3f} : non installé (écrit sous {name}, --force pour l'installer)")
        torch.save({"state_dict": net.state_dict(), "classes": classes, "version": version, "mean": mean, "std": std,
                    "hidden": a.hidden}, out / name)
        (out / "metrics_sequence.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"Modèle {version} (F1 test {f1t:.3f}) écrit dans {out / name}")
        if run is not None:
            import mlflow
            mlflow.log_params({"epochs": a.epochs, "batch": a.batch, "lr": a.lr, "hidden": a.hidden, "seed": a.seed})
            mlflow.log_metric("f1_macro_test", f1t)
            mlflow.log_artifact(str(out / name))
            mlflow.log_artifact(str(out / "metrics_sequence.json"))


if __name__ == "__main__":
    main()
