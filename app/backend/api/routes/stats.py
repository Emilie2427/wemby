"""Tableaux de bord : progression du joueur, équipe, administration (usage, modèles, dérive)."""
import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

import numpy as np
from coachbasket.config import ERREURS, FEATURES
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Feedback, Shot, Team, User, Video
from ..security import can_view_user, current_user, require_role
from ..settings import settings

router = APIRouter(prefix="/api/stats", tags=["Tableaux de bord"])
TIRS = ("Tir en suspension", "Lancer franc")


def _player_shots(db, player_id):
    return db.execute(select(Shot, Video).join(Video).where(Video.owner_id == player_id, Video.status == "terminee")
                      .order_by(Video.created_at)).all()


def player_summary(db, player):
    rows = _player_shots(db, player.id)
    sessions = defaultdict(list)
    for s, v in rows:
        sessions[v.id].append((s, v))
    by_session, err_counter, n_tirs = [], Counter(), 0
    for vid, items in sessions.items():
        v = items[0][1]
        tirs = [s for s, _ in items if s.geste in TIRS]
        notes = [s.note for s in tirs if s.note is not None]
        errs = Counter(e["label"] for s in tirs for e in s.data.get("erreurs", []) if e.get("detectee"))
        err_counter.update(errs)
        n_tirs += len(tirs)
        mes = lambda k: [s.data["mesures"].get(k) for s in tirs if s.data.get("mesures", {}).get(k) is not None]
        mean = lambda xs: round(float(np.mean(xs)), 1) if xs else None
        by_session.append({
            "video_id": vid, "titre": v.title, "date": v.created_at.isoformat(), "nb_tirs": len(tirs),
            "note_moyenne": mean(notes), "coude_lacher": mean(mes("coude_lacher")),
            "genou_min_montee": mean(mes("genou_min_montee")), "hauteur_lacher": mean(mes("hauteur_lacher_tronc")),
            "erreurs": dict(errs),
        })
    notes = [s["note_moyenne"] for s in by_session if s["note_moyenne"] is not None]
    return {
        "joueur": {"id": player.id, "nom": player.name},
        "nb_seances": len(by_session), "nb_tirs": n_tirs,
        "note_moyenne": round(float(np.mean(notes)), 1) if notes else None,
        "derniere_note": notes[-1] if notes else None,
        "evolution": round(notes[-1] - notes[0], 1) if len(notes) >= 2 else None,
        "erreurs_frequentes": [{"erreur": e, "nombre": n, "part": round(n / n_tirs, 3) if n_tirs else 0}
                               for e, n in err_counter.most_common()],
        "seances": by_session,
    }


@router.get("/player")
def player_stats(player_id: int = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    player = db.get(User, player_id or user.id)
    if not player or not can_view_user(user, player):
        raise HTTPException(403, "Accès refusé")
    return player_summary(db, player)


@router.get("/team")
def team_stats(user: User = Depends(require_role("entraineur")), db: Session = Depends(get_db)):
    if not user.team_id:
        return {"equipe": None, "joueurs": []}
    team = db.get(Team, user.team_id)
    players = db.scalars(select(User).where(User.team_id == team.id, User.role == "joueur").order_by(User.name)).all()
    out = []
    for p in players:
        s = player_summary(db, p)
        s.pop("seances")
        s["erreur_principale"] = s["erreurs_frequentes"][0]["erreur"] if s["erreurs_frequentes"] else None
        out.append(s)
    pending = db.scalar(select(func.count(Shot.id)).join(Video).join(User, Video.owner_id == User.id)
                        .where(User.team_id == team.id, Shot.geste.in_(TIRS), ~Shot.feedbacks.any()))
    return {"equipe": {"id": team.id, "nom": team.name, "code": team.code}, "joueurs": out, "tirs_a_valider": pending}


def _agreement(db):
    """Accord entre le diagnostic automatique et la dernière validation d'un entraîneur."""
    rows = db.execute(select(Shot, Feedback).join(Feedback)).all()
    last = {}
    for s, f in rows:
        if s.id not in last or f.created_at > last[s.id][1].created_at:
            last[s.id] = (s, f)
    n = len(last)
    if not n:
        return {"nb_validations": 0}
    geste_ok = sum(1 for s, f in last.values() if s.geste == f.geste)
    per_error = {}
    for e in ERREURS:
        tp = fp = fn = 0
        for s, f in last.values():
            pred = any(x["label"] == e and x.get("detectee") for x in s.data.get("erreurs", []))
            true = e in (f.erreurs or [])
            tp += pred and true
            fp += pred and not true
            fn += (not pred) and true
        per_error[e] = {"precision": round(tp / (tp + fp), 3) if tp + fp else None,
                        "rappel": round(tp / (tp + fn), 3) if tp + fn else None, "positifs": tp + fn}
    by_version = Counter(s.model_version for s, _ in last.values())
    return {"nb_validations": n, "accord_geste": round(geste_ok / n, 3), "par_erreur": per_error,
            "par_version": dict(by_version)}


def _drift(db, days=30):
    """Écart des mesures récentes à la distribution d'entraînement (score z de la moyenne)."""
    ref_path = settings.model_dir / "reference_stats.json"
    if not ref_path.exists():
        return {"disponible": False, "raison": "Aucun modèle entraîné : statistiques de référence absentes"}
    ref = json.loads(ref_path.read_text(encoding="utf-8"))
    since = datetime.now(timezone.utc) - timedelta(days=days)
    shots = db.scalars(select(Shot).where(Shot.created_at >= since, Shot.geste.in_(TIRS))).all()
    if len(shots) < 5:
        return {"disponible": False, "raison": "Moins de 5 tirs analysés sur la période"}
    out = []
    for k in FEATURES:
        vals = [s.data["mesures"].get(k) for s in shots if s.data.get("mesures", {}).get(k) is not None]
        if not vals or k not in ref:
            continue
        mu, sd = ref[k]["mean"], ref[k]["std"] or 1e-6
        z = (float(np.mean(vals)) - mu) / (sd / np.sqrt(len(vals)))
        out.append({"mesure": k, "moyenne_reference": round(mu, 3), "moyenne_recente": round(float(np.mean(vals)), 3),
                    "score_z": round(float(z), 2), "alerte": abs(z) > 3})
    return {"disponible": True, "periode_jours": days, "nb_tirs": len(shots), "mesures": out}


@router.get("/admin")
def admin_stats(user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    since = datetime.now(timezone.utc) - timedelta(days=30)
    vids = db.scalars(select(Video).where(Video.created_at >= since)).all()
    per_day = Counter(v.created_at.date().isoformat() for v in vids)
    status = Counter(v.status for v in db.scalars(select(Video)).all())
    times = [v.processing_seconds for v in vids if v.processing_seconds]
    gestes = Counter(g for (g,) in db.execute(select(Shot.geste)).all())
    from ..worker import diagnoser
    return {
        "utilisateurs": db.scalar(select(func.count(User.id))),
        "seances": dict(status),
        "seances_par_jour": [{"jour": d, "nombre": n} for d, n in sorted(per_day.items())],
        "temps_traitement": {"moyen": round(float(np.mean(times)), 1) if times else None,
                             "p95": round(float(np.percentile(times, 95)), 1) if times else None},
        "tirs_par_geste": dict(gestes),
        "modele_actif": diagnoser().version,
        "accord_validations": _agreement(db),
        "derive": _drift(db),
    }
