from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..db import get_db
from ..metrics import FEEDBACKS
from ..models import Feedback, Shot, User
from ..schemas import FeedbackIn, feedback_out, shot_out
from ..security import can_view_user, current_user

router = APIRouter(prefix="/api/shots", tags=["Tirs et validations"])


def _shot(shot_id, user, db):
    s = db.get(Shot, shot_id)
    if not s:
        raise HTTPException(404, "Tir introuvable")
    if not can_view_user(user, s.video.owner):
        raise HTTPException(403, "Accès refusé")
    return s


@router.get("/{shot_id}")
def get_shot(shot_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return shot_out(_shot(shot_id, user, db))


@router.post("/{shot_id}/feedback", status_code=201)
def add_feedback(shot_id: int, body: FeedbackIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = _shot(shot_id, user, db)
    try:
        body.validate_values()
    except ValueError as e:
        raise HTTPException(422, str(e))
    if user.role == "joueur" and s.video.owner_id != user.id:
        raise HTTPException(403, "Accès refusé")
    f = Feedback(shot_id=s.id, author_id=user.id, geste=body.geste, erreurs=sorted(set(body.erreurs)),
                 resultat=body.resultat, commentaire=body.commentaire)
    db.add(f)
    db.commit()
    db.refresh(f)
    FEEDBACKS.labels(accord_geste=str(body.geste == s.geste).lower()).inc()
    return feedback_out(f)
