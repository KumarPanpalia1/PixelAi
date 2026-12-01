import tempfile
import unittest
from pathlib import Path
from threading import Lock

import numpy as np
from PIL import Image

from app.services.face_recognition import (
    FaceRecognitionEngine,
    FaceRecognitionError,
)


class FakeDetector:
    def __init__(self, detections):
        self.detections = detections
        self.input_size = None

    def setInputSize(self, input_size):
        self.input_size = input_size

    def detect(self, _image):
        return None, self.detections


class FakeRecognizer:
    def alignCrop(self, image, _detection):
        return image

    def feature(self, _aligned):
        return np.arange(1, 129, dtype=np.float32).reshape(1, -1)


class FaceRecognitionEngineTests(unittest.TestCase):
    def _engine(self, detections):
        engine = object.__new__(FaceRecognitionEngine)
        engine.detector = FakeDetector(detections)
        engine.recognizer = FakeRecognizer()
        engine._inference_lock = Lock()
        return engine

    def test_extracts_each_face_and_restores_boxes_to_original_image_size(self):
        detections = np.array(
            [
                [24, 16, 48, 32, *([0] * 10), 0.99],
                [120, 64, 80, 96, *([0] * 10), 0.95],
            ],
            dtype=np.float32,
        )
        engine = self._engine(detections)

        with tempfile.TemporaryDirectory() as directory:
            image_path = Path(directory) / "group.png"
            Image.new("RGB", (3001, 1000), "white").save(image_path)
            faces = engine.extract_faces(image_path)

        self.assertEqual(len(faces), 2)
        self.assertEqual(engine.detector.input_size, (2400, 800))
        self.assertEqual(
            faces[0].bounding_box,
            {"x": 30, "y": 20, "width": 60, "height": 40},
        )
        self.assertEqual(
            faces[1].bounding_box,
            {"x": 150, "y": 80, "width": 100, "height": 120},
        )
        self.assertAlmostEqual(float(np.linalg.norm(faces[0].embedding)), 1.0)
        self.assertAlmostEqual(faces[0].confidence, 0.99, places=5)

    def test_returns_no_embeddings_when_detector_finds_no_faces(self):
        engine = self._engine(None)
        with tempfile.TemporaryDirectory() as directory:
            image_path = Path(directory) / "empty.png"
            Image.new("RGB", (64, 64), "white").save(image_path)
            self.assertEqual(engine.extract_faces(image_path), [])

    def test_missing_model_files_fail_with_setup_guidance(self):
        with tempfile.TemporaryDirectory() as directory:
            detection_path = Path(directory) / "detector.onnx"
            recognition_path = Path(directory) / "recognizer.onnx"
            with self.assertRaisesRegex(FaceRecognitionError, "download_face_models.py"):
                FaceRecognitionEngine(detection_path, recognition_path)


if __name__ == "__main__":
    unittest.main()
