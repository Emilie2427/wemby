#!/usr/bin/env python3
"""Modèle de machine learning classique : geste et erreurs à partir des mesures du tir.

- geste : classification multiclasse (forêt aléatoire, ou XGBoost avec --xgboost)
- erreurs : un classifieur binaire par erreur, entraîné sur les tirs (suspension, lancer franc)
- validation : découpage par vidéo source (aucune vidéo à la fois en entraînement et en test)
- comparaison aux règles de la pré-annotation sur le même jeu de test
- suivi MLflow (paramètres, métriques, modèle enregistré « wemby-diagnostic »)

Sorties dans --models (par défaut ../data/models, partagé avec l'API) :
  diagnostic.joblib, reference_stats.json (pour la détection de dérive), metrics_baseline.json

  python train_baseline.py --data data/dataset.csv
"""
import argparse
import json
from datetime import datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from coachbasket.config import CONFIG
from common import ERR_COLS, ERREURS, FEATURES, TIRS, mlflow_run
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.metrics import classification_report, f1_score, precision_score, recall_score, roc_auc_score
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import make_pipeline


def make_model(kind, n_classes=2, seed=0):
    if kind == "xgboost":
        from xgboost import XGBClassifier
        m = XGBClassifier(n_estimators=300, max_depth=4, learning_rate=0.05, subsample=0.9, colsample_bytree=0.9,
                          random_state=seed, eval_metric="mlogloss" if n_classes > 2 else "logloss")
    else:
        m = RandomForestClassifier(n_estimators=400, min_samples_leaf=2, class_weight="balanced", random_state=seed, n_jobs=-1)
    return make_pipeline(SimpleImputer(strategy="median"), m)


class LabelEncodedModel:
    """XGBoost veut des classes entières : on garde les noms des gestes autour du modèle."""
    def __init__(self, model, classes):
        self.model, self.classes_ = model, np.array(classes)

    def predict_proba(self, X):
        return self.model.predict_proba(X)

    def predict(self, X):
        return self.classes_[self.model.predict_proba(X).argmax(1)]


class DiagnosticPyfunc:
    """Enveloppe MLflow : prend un DataFrame de mesures, renvoie geste et probabilités d'erreurs."""
    def __new__(cls):
        import mlflow.pyfunc

        class _M(mlflow.pyfunc.PythonModel):
            def load_context(self, context):
                self.b = joblib.load(context.artifacts["bundle"])

            def predict(self, context, model_input, params=None):
                X = model_input[self.b["features"]].values
                out = pd.DataFrame({"geste": self.b["geste"].predict(X)})
                for e, m in self.b["erreurs"].items():
                    out[e] = m.predict_proba(X)[:, 1]
                return out
        return _M()


def rule_errors(df):
    """Règles de la pré-annotation appliquées aux mesures (référence de comparaison)."""
    r = {}
    frontal = df["largeur_epaules_tronc"] > CONFIG["frontal_shoulder_ratio"]
    r["Coude écarté"] = frontal & (df["ecart_coude_poignet_tronc"] > CONFIG["elbow_out"])
    r["Flexion des genoux insuffisante"] = df["genou_min_montee"] > CONFIG["knee_min_flexion"]
    r["Lâcher trop bas"] = df["hauteur_lacher_tronc"] < CONFIG["low_release"]
    r["Déséquilibre à la réception"] = df["deplacement_reception_tronc"] > CONFIG["balance_shift"]
    r["Absence d'accompagnement"] = df["accompagnement_ratio"] < CONFIG["follow_ratio"]
    return {k: v.fillna(False).astype(int).values for k, v in r.items()}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default="data/dataset.csv")
    ap.add_argument("--models", default="../data/models")
    ap.add_argument("--xgboost", action="store_true")
    ap.add_argument("--test-size", type=float, default=0.25)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--version", default=None)
    a = ap.parse_args()

    df = pd.read_csv(a.data)
    for k in FEATURES:
        df[k] = pd.to_numeric(df[k], errors="coerce")
    kind = "xgboost" if a.xgboost else "random_forest"
    version = a.version or f"{'xgb' if a.xgboost else 'rf'}-{datetime.now():%Y%m%d-%H%M}"
    split = GroupShuffleSplit(n_splits=1, test_size=a.test_size, random_state=a.seed)
    tr, te = next(split.split(df, groups=df["groupe"]))
    dtr, dte = df.iloc[tr], df.iloc[te]
    # le jeu de test ne contient que des données réelles quand il y en a
    if (dte["origine"] != "synthetique").any():
        dte = dte[dte["origine"] != "synthetique"]
    X, Xt = dtr[FEATURES].values, dte[FEATURES].values
    metrics = {"n_train": int(len(dtr)), "n_test": int(len(dte)), "origines_train": dtr["origine"].value_counts().to_dict()}

    with mlflow_run(version) as run:
        # Geste
        classes = sorted(df["geste"].unique())
        idx = {c: i for i, c in enumerate(classes)}
        gm = make_model(kind, len(classes), a.seed)
        if kind == "xgboost":
            gm.fit(X, dtr["geste"].map(idx).values)
            gm = LabelEncodedModel(gm, classes)
        else:
            gm.fit(X, dtr["geste"].values)
        pred = gm.predict(Xt)
        metrics["geste"] = {"f1_macro": round(f1_score(dte["geste"], pred, average="macro"), 3),
                            "exactitude": round(float(np.mean(pred == dte["geste"].values)), 3),
                            "rapport": classification_report(dte["geste"], pred, output_dict=True, zero_division=0)}
        print("Geste\n" + classification_report(dte["geste"], pred, zero_division=0))

        # Erreurs, sur les tirs uniquement
        str_, ste = dtr[dtr["geste"].isin(TIRS)], dte[dte["geste"].isin(TIRS)]
        rules = rule_errors(ste)
        err_models, metrics["erreurs"] = {}, {}
        for e in ERREURS:
            col = ERR_COLS[e]
            y, yt = str_[col].values, ste[col].values
            if len(np.unique(y)) < 2:
                print(f"{e} : une seule classe en entraînement, ignorée")
                continue
            m = make_model(kind, 2, a.seed)
            m.fit(str_[FEATURES].values, y)
            err_models[e] = m
            p = m.predict_proba(ste[FEATURES].values)[:, 1] if len(ste) else np.array([])
            yh = (p >= 0.5).astype(int)
            res = {"positifs_test": int(yt.sum()), "n_test": int(len(yt))}
            if len(yt):
                res.update(f1=round(f1_score(yt, yh, zero_division=0), 3), precision=round(precision_score(yt, yh, zero_division=0), 3),
                           rappel=round(recall_score(yt, yh, zero_division=0), 3),
                           f1_regles=round(f1_score(yt, rules[e], zero_division=0), 3))
                if len(np.unique(yt)) == 2:
                    res["auc"] = round(roc_auc_score(yt, p), 3)
            metrics["erreurs"][e] = res
            print(f"{e:35s} F1 {res.get('f1', '-')}  (règles : {res.get('f1_regles', '-')})  AUC {res.get('auc', '-')}  positifs test {res['positifs_test']}")

        out = Path(a.models)
        out.mkdir(parents=True, exist_ok=True)
        bundle = {"version": version, "features": FEATURES, "geste": gm, "erreurs": err_models, "type": kind,
                  "entraine_le": datetime.now().isoformat(timespec="seconds"), "metriques": metrics}
        joblib.dump(bundle, out / "diagnostic.joblib")
        ref = {k: {"mean": float(dtr[k].mean()), "std": float(dtr[k].std())} for k in FEATURES}
        (out / "reference_stats.json").write_text(json.dumps(ref, indent=1), encoding="utf-8")
        (out / "metrics_baseline.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"Modèle {version} écrit dans {out / 'diagnostic.joblib'}")

        if run is not None:
            import mlflow
            mlflow.log_params({"type": kind, "n_train": len(dtr), "n_test": len(dte), "seed": a.seed, "features": len(FEATURES)})
            mlflow.log_metric("geste_f1_macro", metrics["geste"]["f1_macro"])
            for e, r in metrics["erreurs"].items():
                for k in ("f1", "precision", "rappel", "auc", "f1_regles"):
                    if k in r:
                        mlflow.log_metric(f"{ERR_COLS[e]}_{k}", r[k])
            mlflow.log_artifact(str(out / "metrics_baseline.json"))
            try:
                mlflow.pyfunc.log_model(name="modele", python_model=DiagnosticPyfunc(),
                                        artifacts={"bundle": str(out / "diagnostic.joblib")},
                                        registered_model_name="wemby-diagnostic")
            except Exception as ex:
                print(f"Enregistrement au registre MLflow impossible : {ex}")


if __name__ == "__main__":
    main()
