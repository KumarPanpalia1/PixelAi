from datetime import timedelta
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STORAGE_ROOT = Path(
    os.environ.get(
        "PIXELAI_STORAGE_DIR",
        str(Path(__file__).resolve().parent / "storage"),
    )
).expanduser()
if not STORAGE_ROOT.is_absolute():
    STORAGE_ROOT = PROJECT_ROOT / STORAGE_ROOT

FACE_MODEL_ROOT = Path(
    os.environ.get(
        "PIXELAI_FACE_MODEL_DIR",
        str(Path(__file__).resolve().parent / "models"),
    )
).expanduser()
if not FACE_MODEL_ROOT.is_absolute():
    FACE_MODEL_ROOT = PROJECT_ROOT / FACE_MODEL_ROOT


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY")
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "false").lower() == "true"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=12)
    SESSION_REFRESH_EACH_REQUEST = True
    MAX_CONTENT_LENGTH = 210 * 1024 * 1024
    MAX_PHOTO_UPLOADS = 20
    MAX_PHOTO_SIZE_BYTES = 10 * 1024 * 1024
    STORAGE_ROOT = str(STORAGE_ROOT)
    FACE_DETECTION_MODEL_PATH = str(
        FACE_MODEL_ROOT / "face_detection_yunet_2023mar.onnx"
    )
    FACE_RECOGNITION_MODEL_PATH = str(
        FACE_MODEL_ROOT / "face_recognition_sface_2021dec.onnx"
    )
    FACE_DETECTION_CONFIDENCE = float(
        os.environ.get("PIXELAI_FACE_DETECTION_CONFIDENCE", "0.9")
    )
    FACE_MATCH_THRESHOLD = float(
        os.environ.get("PIXELAI_FACE_MATCH_THRESHOLD", "0.363")
    )
    MAX_SELFIE_SIZE_BYTES = 10 * 1024 * 1024
    FACE_SEARCH_RESULTS_TOKEN_TTL_SECONDS = 900
    CELERY = {
        "broker_url": os.environ.get(
            "CELERY_BROKER_URL", "redis://127.0.0.1:6379/0"
        ),
        "result_backend": os.environ.get(
            "CELERY_RESULT_BACKEND", "redis://127.0.0.1:6379/1"
        ),
        "task_ignore_result": True,
        "task_serializer": "json",
        "accept_content": ["json"],
        "task_acks_late": True,
        "task_reject_on_worker_lost": True,
        "broker_connection_retry_on_startup": True,
    }
    CORS_ORIGINS = [
        origin.strip()
        for origin in os.environ.get(
            "CORS_ORIGINS", "http://localhost:5173"
        ).split(",")
        if origin.strip()
    ]
