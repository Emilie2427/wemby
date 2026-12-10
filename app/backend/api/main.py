import logging
import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select

from .db import Base, SessionLocal, engine
from .metrics import HTTP, HTTP_LATENCY
from .models import User
from .routes import auth, exports, shots, stats, system, videos
from .security import hash_password
from .settings import settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)


def init_db():
    Base.metadata.create_all(engine)
    db = SessionLocal()
    try:
        if not db.scalar(select(User).where(User.email == settings.admin_email)):
            db.add(User(email=settings.admin_email, name="Administrateur", role="admin",
                        password_hash=hash_password(settings.admin_password)))
            db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app):
    init_db()
    stop = threading.Event()
    if settings.worker_in_process:
        from .worker import recover_stuck, run_forever
        recover_stuck()
        threading.Thread(target=run_forever, args=(stop,), daemon=True, name="worker").start()
    yield
    stop.set()


app = FastAPI(title="Wemby, coach de basket", version="0.1.0", lifespan=lifespan,
              description="API d'analyse du geste de tir : import de vidéos, diagnostic, suivi des joueurs.")
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def count_requests(request, call_next):
    t0 = time.perf_counter()
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        HTTP.labels(request.method, str(response.status_code)).inc()
        HTTP_LATENCY.observe(time.perf_counter() - t0)
    return response


for r in (auth, videos, shots, stats, exports, system):
    app.include_router(r.router)
