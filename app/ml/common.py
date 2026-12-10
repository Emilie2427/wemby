"""Outils partagés par les scripts d'entraînement."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from coachbasket.config import ERREURS, FEATURES, GESTES  # noqa: E402,F401

TIRS = ("Tir en suspension", "Lancer franc")
ERR_COLS = {e: "err_" + e.lower().replace(" ", "_").replace("'", "").replace("é", "e").replace("è", "e")
            .replace("â", "a").replace("à", "a") for e in ERREURS}


def parse_ls_result(result):
    """Résultat Label Studio -> geste, erreurs, résultat, phases [(nom, début_image, fin_image)]."""
    out = {"geste": None, "erreurs": [], "resultat": None, "phases": []}
    for r in result:
        v = r.get("value", {})
        if r.get("from_name") == "geste" and v.get("choices"):
            out["geste"] = v["choices"][0]
        elif r.get("from_name") == "erreurs":
            out["erreurs"] = list(v.get("choices", []))
        elif r.get("from_name") == "resultat" and v.get("choices"):
            out["resultat"] = v["choices"][0]
        elif r.get("type") == "timelinelabels":
            for rg in v.get("ranges", []):
                out["phases"].append((v["timelinelabels"][0], rg["start"], rg["end"]))
    return out


def load_ls_exports(paths):
    """{clip: [annotation, ...]} à partir d'un ou plusieurs exports JSON de Label Studio."""
    by_clip = {}
    for p in paths:
        for t in json.loads(Path(p).read_text(encoding="utf-8")):
            clip = t.get("data", {}).get("clip")
            for a in t.get("annotations", []):
                if a.get("was_cancelled") or not a.get("result"):
                    continue
                lab = parse_ls_result(a["result"])
                if lab["geste"]:
                    lab["annotateur"] = Path(p).stem
                    by_clip.setdefault(clip, []).append(lab)
    return by_clip


def mlflow_run(name, experiment="wemby"):
    """Contexte MLflow si disponible (MLFLOW_TRACKING_URI ou ./mlruns), sinon contexte vide."""
    import contextlib
    try:
        import mlflow
    except ImportError:
        return contextlib.nullcontext(None)
    mlflow.set_experiment(experiment)
    return mlflow.start_run(run_name=name)
