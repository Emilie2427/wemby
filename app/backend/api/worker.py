"""Traitement des séances en attente : squelette, détection des tirs, diagnostic.

Lancement séparé : python -m api.worker   (ou dans le processus de l'API si WORKER_IN_PROCESS=true)
"""
import json
import logging
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from coachbasket.diagnosis import Diagnoser
from coachbasket.pipeline import analyze, overlay
from coachbasket.pose import ensure_model, extract_poses, load_npz, save_npz
from sqlalchemy import select, update

from .db import SessionLocal
from .metrics import ANALYSES, DURATION, ERRORS, SHOTS
from .models import Shot, Video
from .settings import settings
from .storage import get_storage

log = logging.getLogger("wemby.worker")
_diagnoser = None
_model_mtime = None
_lock = threading.Lock()


def _models_mtime():
    files = [settings.model_dir / n for n in ("diagnostic.joblib", "sequence.pt")]
    return tuple(f.stat().st_mtime if f.exists() else 0 for f in files)


def diagnoser() -> Diagnoser:
    """Diagnostic partagé, rechargé automatiquement quand un nouveau modèle est déposé."""
    global _diagnoser, _model_mtime
    with _lock:
        m = _models_mtime()
        if _diagnoser is None or m != _model_mtime:
            _diagnoser = Diagnoser(settings.model_dir)
            _model_mtime = m
        return _diagnoser


def claim_next(db):
    vid = db.scalar(select(Video.id).where(Video.status == "en_attente").order_by(Video.created_at).limit(1))
    if vid is None:
        return None
    res = db.execute(update(Video).where(Video.id == vid, Video.status == "en_attente")
                     .values(status="en_cours", progress=0.0, error=None))
    db.commit()
    return vid if res.rowcount == 1 else None


def process_video(video_id):
    db = SessionLocal()
    st = get_storage()
    t0 = time.time()
    try:
        v = db.get(Video, video_id)
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            if v.poses_key:
                st.download(v.poses_key, d / "poses.npz")
                data = load_npz(d / "poses.npz")
            else:
                src = d / ("video" + Path(v.storage_key).suffix)
                st.download(v.storage_key, src)
                last = [0.0]

                def progress(p):
                    if p - last[0] >= 0.05:
                        last[0] = p
                        db.execute(update(Video).where(Video.id == video_id).values(progress=round(p * 0.9, 3)))
                        db.commit()

                model = ensure_model(settings.pose_model_path)
                data = extract_poses(src, model, progress)
                save_npz(data, d / "poses.npz")
                v.poses_key = f"videos/{v.id}/poses.npz"
                st.put_file(v.poses_key, d / "poses.npz")
            diag = diagnoser()
            shots = analyze(data, diag)
            ov = overlay(data)
            v.overlay_key = f"videos/{v.id}/overlay.json"
            st.put_bytes(v.overlay_key, json.dumps(ov).encode(), "application/json")
        for s in list(v.shots):
            db.delete(s)
        db.flush()
        for s in shots:
            db.add(Shot(video_id=v.id, index=s["index"], debut=s["debut"], fin=s["fin"], geste=s["geste"],
                        note=s["note"], data=s, model_version=s["version_modele"]))
            SHOTS.labels(geste=s["geste"]).inc()
            for e in s["erreurs"]:
                if e["detectee"]:
                    ERRORS.labels(erreur=e["label"]).inc()
        t = data["t"]
        v.duration = float(t[-1]) if len(t) else 0.0
        v.fps = v.fps or float(data["fps"])
        v.width, v.height = v.width or int(data["width"]), v.height or int(data["height"])
        v.status, v.progress, v.model_version = "terminee", 1.0, diag.version
        v.processed_at = datetime.now(timezone.utc)
        v.processing_seconds = round(time.time() - t0, 2)
        db.commit()
        ANALYSES.labels(statut="terminee").inc()
        DURATION.observe(time.time() - t0)
        log.info("Séance %s analysée : %d tir(s) en %.1fs", video_id, len(shots), time.time() - t0)
    except Exception as e:
        db.rollback()
        log.exception("Échec de l'analyse de la séance %s", video_id)
        db.execute(update(Video).where(Video.id == video_id).values(status="echec", error=str(e)[:500]))
        db.commit()
        ANALYSES.labels(statut="echec").inc()
    finally:
        db.close()


def run_once():
    db = SessionLocal()
    try:
        vid = claim_next(db)
    finally:
        db.close()
    if vid is not None:
        process_video(vid)
    return vid


def run_forever(stop: threading.Event = None):
    log.info("Worker démarré")
    while not (stop and stop.is_set()):
        try:
            if run_once() is None:
                time.sleep(settings.worker_poll_seconds)
        except Exception:
            log.exception("Erreur du worker")
            time.sleep(settings.worker_poll_seconds)


def recover_stuck():
    """Remet en attente les analyses interrompues (arrêt brutal pendant un traitement)."""
    db = SessionLocal()
    try:
        db.execute(update(Video).where(Video.status == "en_cours").values(status="en_attente"))
        db.commit()
    finally:
        db.close()


if __name__ == "__main__":
    import os

    from prometheus_client import start_http_server

    from .main import init_db

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    init_db()
    recover_stuck()
    start_http_server(int(os.environ.get("WORKER_METRICS_PORT", "9101")))
    run_forever()
