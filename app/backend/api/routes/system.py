from coachbasket.config import CORRECTIONS, ERREURS, GESTES, PHASES
from fastapi import APIRouter, Depends
from fastapi.responses import Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ..db import get_db
from ..metrics import QUEUE
from ..models import User, Video
from ..security import require_role
from ..storage import get_storage

router = APIRouter(tags=["Système"])


@router.get("/api/health")
def health(db: Session = Depends(get_db)):
    from ..worker import diagnoser
    checks = {}
    try:
        db.execute(text("select 1"))
        checks["base"] = "ok"
    except Exception as e:
        checks["base"] = str(e)
    try:
        get_storage().ping()
        checks["stockage"] = "ok"
    except Exception as e:
        checks["stockage"] = str(e)
    return {"statut": "ok" if all(v == "ok" for v in checks.values()) else "degrade", **checks,
            "modele": diagnoser().version}


@router.get("/api/referentiel")
def referentiel():
    return {"gestes": GESTES, "erreurs": ERREURS, "phases": PHASES,
            "corrections": {k: v["texte"] for k, v in CORRECTIONS.items()}}


@router.get("/api/models")
def model_info(user: User = Depends(require_role("entraineur"))):
    from ..worker import diagnoser
    return {"version": diagnoser().version}


@router.post("/api/models/reload")
def model_reload(user: User = Depends(require_role("admin"))):
    from ..worker import diagnoser
    d = diagnoser()
    d.reload()
    return {"version": d.version}


@router.get("/metrics")
def metrics(db: Session = Depends(get_db)):
    QUEUE.set(db.scalar(select(func.count(Video.id)).where(Video.status == "en_attente")) or 0)
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
