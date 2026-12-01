from dataclasses import dataclass
from pathlib import Path
from threading import Lock

import cv2
import numpy as np
from PIL import Image, ImageOps

from app.models.face_embedding import FACE_EMBEDDING_DIMENSION

DETECTION_INPUT_SIZE = (320, 320)
MAX_DETECTION_DIMENSION = 2400


class FaceRecognitionError(RuntimeError):
    pass


@dataclass(frozen=True)
class DetectedFace:
    embedding: list[float]
    bounding_box: dict[str, int]
    confidence: float


class FaceRecognitionEngine:
    def __init__(
        self,
        detection_model_path,
        recognition_model_path,
        detection_confidence=0.9,
    ):
        model_paths = (Path(detection_model_path), Path(recognition_model_path))
        missing_models = [path for path in model_paths if not path.is_file()]
        if missing_models:
            names = ", ".join(path.name for path in missing_models)
            raise FaceRecognitionError(
                f"Face models are missing ({names}). Run "
                "`python backend\\scripts\\download_face_models.py` before "
                "starting a Celery worker."
            )
        if not 0.0 <= detection_confidence <= 1.0:
            raise FaceRecognitionError(
                "Face detection confidence must be between 0 and 1."
            )

        self._inference_lock = Lock()
        try:
            self.detector = cv2.FaceDetectorYN.create(
                str(model_paths[0]),
                "",
                DETECTION_INPUT_SIZE,
                detection_confidence,
                0.3,
                5000,
            )
            self.recognizer = cv2.FaceRecognizerSF.create(
                str(model_paths[1]),
                "",
            )
        except cv2.error as error:
            raise FaceRecognitionError("Could not load the configured face models.") from error
        if self.detector is None or self.recognizer is None:
            raise FaceRecognitionError("Could not initialize the configured face models.")

    def extract_faces(self, image_path):
        with self._inference_lock:
            return self._extract_faces_unlocked(image_path)

    def _extract_faces_unlocked(self, image_path):
        image_path = Path(image_path)
        try:
            with Image.open(image_path) as source:
                rgb = np.asarray(ImageOps.exif_transpose(source).convert("RGB"))
        except (Image.DecompressionBombError, Image.DecompressionBombWarning, OSError, ValueError) as error:
            raise FaceRecognitionError("The stored photo could not be decoded.") from error

        height, width = rgb.shape[:2]
        if width <= 0 or height <= 0:
            raise FaceRecognitionError("The stored photo has invalid dimensions.")

        scale = min(1.0, MAX_DETECTION_DIMENSION / max(width, height))
        if scale < 1.0:
            detection_width = max(1, round(width * scale))
            detection_height = max(1, round(height * scale))
        else:
            detection_height, detection_width = height, width

        try:
            bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
            if scale < 1.0:
                bgr = cv2.resize(
                    bgr,
                    (detection_width, detection_height),
                    interpolation=cv2.INTER_AREA,
                )
            self.detector.setInputSize((detection_width, detection_height))
            _, detections = self.detector.detect(bgr)
        except cv2.error as error:
            raise FaceRecognitionError("The face detector could not process the photo.") from error
        if detections is None or len(detections) == 0:
            return []

        scale_x = width / detection_width
        scale_y = height / detection_height
        faces = []
        for detection in detections:
            try:
                aligned = self.recognizer.alignCrop(bgr, detection)
                raw_embedding = self.recognizer.feature(aligned)
            except cv2.error as error:
                raise FaceRecognitionError(
                    "The face recognizer could not align or embed a detected face."
                ) from error
            vector = np.asarray(raw_embedding, dtype=np.float32).reshape(-1)
            if vector.size != FACE_EMBEDDING_DIMENSION or not np.isfinite(vector).all():
                raise FaceRecognitionError("The recognition model returned an invalid embedding.")

            norm = float(np.linalg.norm(vector))
            if norm <= 0.0:
                raise FaceRecognitionError("The recognition model returned an empty embedding.")
            vector /= norm

            x, y, box_width, box_height = (
                float(value) for value in detection[:4]
            )
            left = max(0, min(width, round(x * scale_x)))
            top = max(0, min(height, round(y * scale_y)))
            right = max(left, min(width, round((x + box_width) * scale_x)))
            bottom = max(top, min(height, round((y + box_height) * scale_y)))
            faces.append(
                DetectedFace(
                    embedding=vector.tolist(),
                    bounding_box={
                        "x": left,
                        "y": top,
                        "width": right - left,
                        "height": bottom - top,
                    },
                    confidence=float(detection[-1]),
                )
            )
        return faces


def get_face_recognition_engine(app):
    lock = app.extensions.setdefault("face_recognition_engine_lock", Lock())
    with lock:
        engine = app.extensions.get("face_recognition_engine")
        if engine is None:
            engine = FaceRecognitionEngine(
                app.config["FACE_DETECTION_MODEL_PATH"],
                app.config["FACE_RECOGNITION_MODEL_PATH"],
                app.config["FACE_DETECTION_CONFIDENCE"],
            )
            app.extensions["face_recognition_engine"] = engine
        return engine
