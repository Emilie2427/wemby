import secrets

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Team, User
from ..schemas import JoinIn, LoginIn, RegisterIn, TeamIn, TokenOut, user_out
from ..security import create_token, current_user, hash_password, require_role, verify_password

router = APIRouter(prefix="/api", tags=["Comptes et équipes"])


def _token(user):
    return TokenOut(access_token=create_token(user), user=user_out(user))


@router.post("/auth/register", response_model=TokenOut, status_code=201)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "Un compte existe déjà avec cette adresse")
    team = None
    if body.team_code:
        team = db.scalar(select(Team).where(Team.code == body.team_code.strip().upper()))
        if not team:
            raise HTTPException(404, "Code d'équipe inconnu")
    user = User(email=email, name=body.name.strip(), password_hash=hash_password(body.password), role=body.role,
                team_id=team.id if team else None)
    db.add(user)
    db.commit()
    return _token(user)


@router.post("/auth/login", response_model=TokenOut)
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    return _login(form.username, form.password, db)


@router.post("/auth/login-json", response_model=TokenOut)
def login_json(body: LoginIn, db: Session = Depends(get_db)):
    return _login(body.email, body.password, db)


def _login(email, password, db):
    user = db.scalar(select(User).where(User.email == email.lower()))
    if not user or not verify_password(password, user.password_hash):
        raise HTTPException(401, "Adresse ou mot de passe incorrect")
    return _token(user)


@router.get("/auth/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = user_out(user)
    team = db.get(Team, user.team_id) if user.team_id else None
    d["equipe"] = {"id": team.id, "nom": team.name, "code": team.code if user.role != "joueur" else None} if team else None
    return d


@router.post("/teams", status_code=201)
def create_team(body: TeamIn, user: User = Depends(require_role("entraineur")), db: Session = Depends(get_db)):
    code = secrets.token_hex(3).upper()
    while db.scalar(select(Team).where(Team.code == code)):
        code = secrets.token_hex(3).upper()
    team = Team(name=body.name.strip(), code=code, coach_id=user.id)
    db.add(team)
    db.flush()
    user.team_id = team.id
    db.commit()
    return {"id": team.id, "nom": team.name, "code": team.code}


@router.post("/teams/join")
def join_team(body: JoinIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    team = db.scalar(select(Team).where(Team.code == body.code.strip().upper()))
    if not team:
        raise HTTPException(404, "Code d'équipe inconnu")
    user.team_id = team.id
    db.commit()
    return {"id": team.id, "nom": team.name}
