"""Diagnostic d'un tir : modèle entraîné s'il est disponible, règles sinon."""
import json
import logging
from pathlib import Path

import numpy as np

from .config import CONFIG, ERREURS, FEATURES, GESTES

log = logging.getLogger(__name__)
RULES_VERSION = "regles-v1"


class Diagnoser:
    """Charge depuis model_dir :
    - diagnostic.joblib : {"version", "features", "geste": modèle sklearn, "erreurs": {label: modèle sklearn}}
    - sequence.pt (optionnel) : modèle séquentiel PyTorch pour le geste (voir ml/train_sequence.py)
    """

    def __init__(self, model_dir=None):
        self.model_dir = Path(model_dir) if model_dir else None
        self.tabular = None
        self.sequence = None
        self.reload()

    def reload(self):
        self.tabular, self.sequence = None, None
        if not self.model_dir:
            return
        p = self.model_dir / "diagnostic.joblib"
        if p.exists():
            try:
                import joblib
                self.tabular = joblib.load(p)
                log.info("Modèle tabulaire chargé : %s", self.tabular.get("version"))
            except Exception as e:  # modèle illisible : on reste sur les règles
                log.warning("Modèle tabulaire illisible (%s), règles utilisées", e)
        p = self.model_dir / "sequence.pt"
        if p.exists():
            try:
                from .sequence import SequenceModel
                self.sequence = SequenceModel.load(p)
                log.info("Modèle séquentiel chargé : %s", self.sequence.version)
            except Exception as e:
                log.warning("Modèle séquentiel indisponible (%s)", e)

    @property
    def version(self):
        parts = []
        if self.tabular:
            parts.append(self.tabular.get("version", "tabulaire"))
        if self.sequence:
            parts.append(self.sequence.version)
        return " + ".join(parts) or RULES_VERSION

    def predict(self, features, rule_geste, rule_errors, valid_ratio, seq=None):
        """Retourne geste, probabilités par geste, et liste des erreurs avec probabilité."""
        # Garde-fous : un tir inexploitable reste inexploitable quel que soit le modèle
        if rule_geste == "Inexploitable" or valid_ratio < CONFIG["min_valid_ratio"]:
            return "Inexploitable", {"Inexploitable": 1.0}, [], RULES_VERSION

        x = np.array([[np.nan if features.get(k) is None else float(features[k]) for k in FEATURES]])  # le pipeline impute les manques
        geste, geste_proba = rule_geste, {rule_geste: 1.0}
        if self.sequence is not None and seq is not None:
            try:
                geste_proba = self.sequence.predict_proba(seq)
                geste = max(geste_proba, key=geste_proba.get)
            except Exception as e:
                log.warning("Prédiction séquentielle impossible : %s", e)
        elif self.tabular and self.tabular.get("geste") is not None:
            m = self.tabular["geste"]
            proba = m.predict_proba(x)[0]
            geste_proba = {str(c): round(float(p), 3) for c, p in zip(m.classes_, proba)}
            geste = max(geste_proba, key=geste_proba.get)

        errors = []
        if geste in ("Tir en suspension", "Lancer franc"):
            models = (self.tabular or {}).get("erreurs", {})
            for label in ERREURS:
                if geste == "Lancer franc" and label == "Déséquilibre à la réception":
                    continue
                if label in models:
                    p = float(models[label].predict_proba(x)[0][1])
                else:
                    p = 1.0 if label in rule_errors else 0.0
                errors.append({"label": label, "probabilite": round(p, 3), "detectee": p >= 0.5})
        return geste, geste_proba, errors, self.version


def load_json(path, default=None):
    p = Path(path)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


__all__ = ["Diagnoser", "GESTES", "ERREURS", "RULES_VERSION", "load_json"]
