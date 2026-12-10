import os
import sys
import tempfile
from pathlib import Path

# Environnement isolé, fixé avant tout import de l'application
_tmp = tempfile.mkdtemp(prefix="wemby-tests-")
os.environ.update(DATA_DIR=_tmp, WORKER_IN_PROCESS="false", STORAGE_BACKEND="local", JWT_SECRET="secret-de-test-suffisamment-long-pour-hs256",
                  ADMIN_EMAIL="admin@wemby.fr", ADMIN_PASSWORD="admin", MODEL_DIR=str(Path(_tmp) / "models"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
