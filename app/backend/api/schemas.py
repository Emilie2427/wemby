from datetime import datetime
from typing import Literal, Optional

from coachbasket.config import ERREURS, GESTES
from pydantic import BaseModel, EmailStr, Field


class RegisterIn(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=6, max_length=128)
    role: Literal["joueur", "entraineur"] = "joueur"
    team_code: Optional[str] = None


class LoginIn(BaseModel):
    email: str
    password: str


class UserOut(BaseModel):
    id: int
    email: str
    name: str
    role: str
    team_id: Optional[int]
    model_config = {"from_attributes": True}


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class TeamIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class JoinIn(BaseModel):
    code: str


class SimulatedIn(BaseModel):
    title: str = "Séance simulée"
    fps: float = 30.0
    width: int = 640
    height: int = 360
    kp: list = Field(description="Squelettes (N, 33, 3) en pixels")
    created_at: Optional[datetime] = None


class FeedbackIn(BaseModel):
    geste: str
    erreurs: list[str] = []
    resultat: Optional[Literal["Réussi", "Raté", "Non visible"]] = None
    commentaire: Optional[str] = None

    def validate_values(self):
        if self.geste not in GESTES:
            raise ValueError(f"Geste inconnu : {self.geste}")
        bad = [e for e in self.erreurs if e not in ERREURS]
        if bad:
            raise ValueError(f"Erreur inconnue : {bad[0]}")


def user_out(u):
    return UserOut.model_validate(u).model_dump()


def feedback_out(f):
    return {"id": f.id, "auteur": f.author.name, "role_auteur": f.author.role, "geste": f.geste, "erreurs": f.erreurs,
            "resultat": f.resultat, "commentaire": f.commentaire, "date": f.created_at.isoformat()}


def shot_out(s, full=True):
    d = {"id": s.id, "index": s.index, "debut": s.debut, "fin": s.fin, "geste": s.geste, "note": s.note,
         "version_modele": s.model_version}
    if full:
        d.update({k: v for k, v in s.data.items() if k not in d})
        d["validations"] = [feedback_out(f) for f in s.feedbacks]
    else:
        d["erreurs_detectees"] = [e["label"] for e in s.data.get("erreurs", []) if e.get("detectee")]
        d["valide"] = bool(s.feedbacks)
    return d


def video_out(v, with_shots=False):
    d = {"id": v.id, "titre": v.title, "fichier": v.filename, "source": v.source, "statut": v.status,
         "progression": round(v.progress or 0, 3), "erreur": v.error, "duree": v.duration, "fps": v.fps,
         "largeur": v.width, "hauteur": v.height, "a_video": bool(v.storage_key),
         "temps_traitement": v.processing_seconds, "version_modele": v.model_version,
         "date": v.created_at.isoformat(), "joueur": {"id": v.owner.id, "nom": v.owner.name}}
    shots = v.shots
    notes = [s.note for s in shots if s.note is not None]
    d["nb_tirs"] = len(shots)
    d["note_moyenne"] = round(sum(notes) / len(notes), 1) if notes else None
    if with_shots:
        d["tirs"] = [shot_out(s) for s in shots]
    return d
