import re
import tempfile
from pathlib import Path

import numpy as np
from coachbasket.pose import poses_from_array, save_npz
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..metrics import UPLOADS
from ..models import User, Video
from ..schemas import SimulatedIn, video_out
from ..security import can_view_user, current_user, current_user_query
from ..settings import settings
from ..storage import get_storage

router = APIRouter(prefix="/api/videos", tags=["Vidéos et analyses"])
ALLOWED = {".mp4", ".mov", ".m4v", ".webm", ".avi", ".mkv"}


def get_video(video_id, user, db, write=False) -> Video:
    v = db.get(Video, video_id)
    if not v:
        raise HTTPException(404, "Vidéo introuvable")
    if write and not (v.owner_id == user.id or user.role == "admin"):
        raise HTTPException(403, "Accès refusé")
    if not can_view_user(user, v.owner):
        raise HTTPException(403, "Accès refusé")
    return v


async def _save_upload(file: UploadFile, title, user, db) -> Video:
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED:
        raise HTTPException(415, f"Format non pris en charge ({ext or 'inconnu'}). Formats acceptés : {', '.join(sorted(ALLOWED))}")
    limit = settings.max_upload_mb * 1024 * 1024
    with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp:
        size = 0
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > limit:
                Path(tmp.name).unlink(missing_ok=True)
                raise HTTPException(413, f"Vidéo trop lourde (maximum {settings.max_upload_mb} Mo)")
            tmp.write(chunk)
    v = Video(owner_id=user.id, title=(title or Path(file.filename).stem)[:200], filename=file.filename,
              content_type=file.content_type or "video/mp4", status="en_attente")
    db.add(v)
    db.flush()
    v.storage_key = f"videos/{v.id}/original{ext}"
    try:
        get_storage().put_file(v.storage_key, tmp.name, v.content_type)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    db.commit()
    UPLOADS.labels(source="upload").inc()
    return v


@router.post("", status_code=201)
async def upload(file: UploadFile = File(...), title: str = Form(None), user: User = Depends(current_user),
                 db: Session = Depends(get_db)):
    v = await _save_upload(file, title, user, db)
    return video_out(v)


@router.post("/batch", status_code=201)
async def upload_batch(files: list[UploadFile] = File(...), user: User = Depends(current_user),
                       db: Session = Depends(get_db)):
    return [video_out(await _save_upload(f, None, user, db)) for f in files]


@router.post("/simulated", status_code=201)
def upload_simulated(body: SimulatedIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    kp = np.array(body.kp, dtype=np.float32)
    if kp.ndim != 3 or kp.shape[1:] != (33, 3) or len(kp) < 10:
        raise HTTPException(422, "kp doit être de forme (N>=10, 33, 3)")
    v = Video(owner_id=user.id, title=body.title[:200], source="simulation", status="en_attente",
              fps=body.fps, width=body.width, height=body.height)
    if body.created_at:
        v.created_at = body.created_at
    db.add(v)
    db.flush()
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "poses.npz"
        save_npz(poses_from_array(kp, body.fps, body.width, body.height), p)
        v.poses_key = f"videos/{v.id}/poses.npz"
        get_storage().put_file(v.poses_key, p)
    db.commit()
    UPLOADS.labels(source="simulation").inc()
    return video_out(v)


@router.get("")
def list_videos(player_id: int = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    owner_id = player_id or user.id
    owner = db.get(User, owner_id)
    if not owner or not can_view_user(user, owner):
        raise HTTPException(403, "Accès refusé")
    vids = db.scalars(select(Video).where(Video.owner_id == owner_id).order_by(Video.created_at.desc())).all()
    return [video_out(v) for v in vids]


@router.get("/{video_id}")
def get_one(video_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return video_out(get_video(video_id, user, db), with_shots=True)


@router.get("/{video_id}/overlay")
def get_overlay(video_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    v = get_video(video_id, user, db)
    if not v.overlay_key:
        raise HTTPException(404, "Squelette pas encore disponible")
    return Response(get_storage().get_bytes(v.overlay_key), media_type="application/json")


@router.get("/{video_id}/file")
def get_file(video_id: int, request: Request, user: User = Depends(current_user_query), db: Session = Depends(get_db)):
    v = get_video(video_id, user, db)
    if not v.storage_key:
        raise HTTPException(404, "Pas de fichier vidéo pour cette séance")
    st = get_storage()
    size = st.size(v.storage_key)
    rng = request.headers.get("range")
    start, end = 0, size - 1
    if rng:
        m = re.match(r"bytes=(\d*)-(\d*)", rng)
        if m:
            if m.group(1):
                start = int(m.group(1))
                end = int(m.group(2)) if m.group(2) else size - 1
            else:
                start = max(0, size - int(m.group(2)))
        end = min(end, size - 1)
        if start > end:
            return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})
    headers = {"Accept-Ranges": "bytes", "Content-Length": str(end - start + 1)}
    if rng:
        headers["Content-Range"] = f"bytes {start}-{end}/{size}"
    return StreamingResponse(st.iter_range(v.storage_key, start, end), status_code=206 if rng else 200,
                             media_type=v.content_type or "video/mp4", headers=headers)


@router.post("/{video_id}/reanalyze")
def reanalyze(video_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    v = get_video(video_id, user, db, write=True)
    if v.status == "en_cours":
        raise HTTPException(409, "Analyse déjà en cours")
    v.status, v.progress, v.error = "en_attente", 0.0, None
    db.commit()
    return video_out(v)


@router.delete("/{video_id}", status_code=204)
def delete(video_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    v = get_video(video_id, user, db, write=True)
    st = get_storage()
    for k in (v.storage_key, v.poses_key, v.overlay_key):
        if k:
            try:
                st.delete(k)
            except Exception:
                pass
    db.delete(v)
    db.commit()
    return Response(status_code=204)
