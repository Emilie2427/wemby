import numpy as np
import pytest
from coachbasket.config import ERREURS
from coachbasket.diagnosis import Diagnoser
from coachbasket.pipeline import analyze, overlay, score_shot
from coachbasket.pose import poses_from_array
from coachbasket.synthetic import H, W, session_sequence, shot_sequence


def run(kp, fps=30.0):
    return analyze(poses_from_array(kp, fps, W, H), Diagnoser("/nonexistent"))


def test_tir_propre_detecte_sans_erreur():
    shots = run(shot_sequence([], rng=np.random.default_rng(0)))
    assert len(shots) == 1
    s = shots[0]
    assert s["geste"] == "Tir en suspension"
    assert not [e for e in s["erreurs"] if e["detectee"]]
    assert s["note"] == 100
    assert [p["phase"] for p in s["phases"]] == ["Préparation", "Montée", "Lâcher", "Accompagnement"]


@pytest.mark.parametrize("erreur", ERREURS)
def test_erreur_injectee_detectee(erreur):
    hits = 0
    for seed in range(5):
        shots = run(shot_sequence([erreur], rng=np.random.default_rng(seed)))
        if shots and erreur in [e["label"] for e in shots[0]["erreurs"] if e["detectee"]]:
            hits += 1
    assert hits >= 4, f"{erreur} détectée {hits}/5"


def test_lancer_franc():
    shots = run(shot_sequence([], "Lancer franc", rng=np.random.default_rng(1)))
    assert shots and shots[0]["geste"] == "Lancer franc"
    assert "Déséquilibre à la réception" not in [e["label"] for e in shots[0]["erreurs"]]


def test_seance_plusieurs_tirs():
    kp, truth = session_sequence(5, 0.0, rng=np.random.default_rng(2))
    assert len(run(kp)) == len(truth)


def test_score():
    assert score_shot("Tir en suspension", []) == 100
    assert score_shot("Autre geste", []) is None
    low = score_shot("Tir en suspension", [{"label": "Coude écarté", "probabilite": 1.0, "detectee": True}])
    assert low == 80


def test_overlay_normalise():
    ov = overlay(poses_from_array(shot_sequence([], rng=np.random.default_rng(3)), 30.0, W, H))
    assert len(ov["t"]) == len(ov["points"]) > 0
    pts = np.array([p[:2] for f in ov["points"] for p in f if p is not None], dtype=float)
    assert pts.size and pts.min() >= -0.1 and pts.max() <= 1.1
