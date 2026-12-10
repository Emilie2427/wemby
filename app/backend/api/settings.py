import os
from pathlib import Path


def _bool(v, default=False):
    return default if v is None else v.strip().lower() in ("1", "true", "yes", "oui")


class Settings:
    def __init__(self):
        e = os.environ.get
        # app/data par défaut, partagé avec ml/ (les modèles entraînés arrivent dans app/data/models)
        self.data_dir = Path(e("DATA_DIR", str(Path(__file__).resolve().parents[2] / "data"))).resolve()
        self.database_url = e("DATABASE_URL", f"sqlite:///{self.data_dir / 'wemby.db'}")
        self.storage_backend = e("STORAGE_BACKEND", "local")          # local | s3
        self.storage_dir = Path(e("STORAGE_DIR", str(self.data_dir / "storage"))).resolve()
        self.s3_endpoint = e("S3_ENDPOINT", "http://minio:9000")
        self.s3_access_key = e("S3_ACCESS_KEY", "wemby")
        self.s3_secret_key = e("S3_SECRET_KEY", "wemby-secret")
        self.s3_bucket = e("S3_BUCKET", "wemby")
        self.jwt_secret = e("JWT_SECRET", "change-me-en-production-avec-une-cle-longue-et-aleatoire")
        self.jwt_hours = int(e("JWT_HOURS", "72"))
        self.pose_model_path = Path(e("POSE_MODEL_PATH", str(self.data_dir / "models" / "pose_landmarker_full.task")))
        self.model_dir = Path(e("MODEL_DIR", str(self.data_dir / "models")))
        self.admin_email = e("ADMIN_EMAIL", "admin@wemby.fr")
        self.admin_password = e("ADMIN_PASSWORD", "admin")
        self.max_upload_mb = int(e("MAX_UPLOAD_MB", "300"))
        self.cors_origins = [o for o in e("CORS_ORIGINS", "http://localhost:5173,http://localhost:8080").split(",") if o]
        self.worker_in_process = _bool(e("WORKER_IN_PROCESS"), True)
        self.worker_poll_seconds = float(e("WORKER_POLL_SECONDS", "2"))


settings = Settings()
