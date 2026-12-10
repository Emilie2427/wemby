FROM python:3.12-slim

# bibliothèques système utilisées par OpenCV et MediaPipe
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libegl1 libgles2 curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# PyTorch (CPU) pour le modèle séquentiel. --build-arg WITH_TORCH=false pour une image plus légère :
# l'application utilise alors le modèle classique ou les règles.
ARG WITH_TORCH=true
RUN if [ "$WITH_TORCH" = "true" ]; then pip install --no-cache-dir torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu; fi

# modèle de squelette MediaPipe téléchargé à la construction
RUN mkdir -p /opt/models && curl -fsSL -o /opt/models/pose_landmarker_full.task \
    https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/latest/pose_landmarker_full.task

COPY api ./api
COPY coachbasket ./coachbasket

ENV DATA_DIR=/data MODEL_DIR=/data/models POSE_MODEL_PATH=/opt/models/pose_landmarker_full.task PYTHONUNBUFFERED=1
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s CMD curl -fs http://localhost:8000/api/health || exit 1
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
