"""Extraction du squelette image par image avec MediaPipe Pose Landmarker."""
import os
import urllib.request
from pathlib import Path

import numpy as np

from .config import CONFIG

MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
             "pose_landmarker_full/float16/latest/pose_landmarker_full.task")


def ensure_model(path) -> Path:
    path = Path(path)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(MODEL_URL, path)
    return path


def extract_poses(video, model_path, progress=None, max_side=None, stride=None):
    """Retourne un dict : kp (N,33,3) en px de l'image d'analyse, t (N,), npeople, cut, fps, width, height."""
    import cv2
    import mediapipe as mp
    from mediapipe.tasks import python as mpp
    from mediapipe.tasks.python import vision

    max_side = max_side or CONFIG["analysis_max_side"]
    stride = stride or CONFIG["stride"]
    opts = vision.PoseLandmarkerOptions(
        base_options=mpp.BaseOptions(model_asset_path=str(model_path)),
        running_mode=vision.RunningMode.VIDEO,
        num_poses=2,
    )
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise ValueError("Vidéo illisible")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    n_total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    kps, times, npeople, cuts = [], [], [], []
    prev_hist = None
    idx = 0
    w = h = 0
    with vision.PoseLandmarker.create_from_options(opts) as lm:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            if idx % stride:
                idx += 1
                continue
            fh, fw = frame.shape[:2]
            s = max_side / max(fh, fw)
            if s < 1:
                frame = cv2.resize(frame, (int(fw * s), int(fh * s)))
            h, w = frame.shape[:2]
            hsv = cv2.cvtColor(cv2.resize(frame, (160, 90)), cv2.COLOR_BGR2HSV)
            hist = cv2.calcHist([hsv], [0, 1], None, [32, 32], [0, 180, 0, 256])
            cv2.normalize(hist, hist)
            cut = prev_hist is not None and cv2.compareHist(prev_hist, hist, cv2.HISTCMP_CORREL) < CONFIG["cut_threshold"]
            prev_hist = hist
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            res = lm.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), int(idx * 1000 / fps))
            kp = np.full((33, 3), np.nan, dtype=np.float32)
            poses = res.pose_landmarks or []
            if poses:
                def area(p):
                    xs = [q.x for q in p]
                    ys = [q.y for q in p]
                    return (max(xs) - min(xs)) * (max(ys) - min(ys))
                main = max(poses, key=area)
                kp = np.array([[q.x * w, q.y * h, q.visibility if q.visibility is not None else 1.0] for q in main],
                              dtype=np.float32)
            kps.append(kp)
            times.append(idx / fps)
            npeople.append(len(poses))
            cuts.append(cut)
            idx += 1
            if progress and n_total and idx % 60 < stride:
                progress(min(1.0, idx / n_total))
    cap.release()
    return {
        "kp": np.stack(kps) if kps else np.zeros((0, 33, 3), np.float32),
        "t": np.array(times, dtype=np.float32),
        "npeople": np.array(npeople, dtype=np.int8),
        "cut": np.array(cuts, dtype=bool),
        "fps": float(fps),
        "width": int(w),
        "height": int(h),
    }


def poses_from_array(kp, fps=30.0, width=640, height=360, npeople=None):
    """Construit la même structure à partir de squelettes déjà calculés (simulateur, tests)."""
    kp = np.asarray(kp, dtype=np.float32)
    n = len(kp)
    return {
        "kp": kp,
        "t": (np.arange(n) / fps).astype(np.float32),
        "npeople": np.ones(n, np.int8) if npeople is None else np.asarray(npeople, np.int8),
        "cut": np.zeros(n, bool),
        "fps": float(fps),
        "width": int(width),
        "height": int(height),
    }


def save_npz(data, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.stem}.{os.getpid()}.tmp.npz")
    np.savez_compressed(tmp, **{k: np.asarray(v) for k, v in data.items()})
    os.replace(tmp, path)


def load_npz(path):
    d = np.load(path)
    out = {k: d[k] for k in d.files}
    for k in ("fps", "width", "height"):
        if k in out:
            out[k] = out[k].item()
    return out
