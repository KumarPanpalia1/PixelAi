import io
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from app import create_app, db
from app.models import Event, Photo
from app.services.face_recognition import DetectedFace


class FakeFaceEngine:
    def __init__(self, faces):
        self.faces = faces
        self.calls = 0
        self.last_path = None

    def extract_faces(self, image_path):
        self.calls += 1
        self.last_path = Path(image_path)
        return self.faces


class FaceSearchRouteTests(unittest.TestCase):
    def setUp(self):
        self.storage_dir = tempfile.TemporaryDirectory()
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-secret-key",
                "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                "SQLALCHEMY_ENGINE_OPTIONS": {},
                "STORAGE_ROOT": self.storage_dir.name,
                "MAX_CONTENT_LENGTH": 20 * 1024 * 1024,
                "MAX_SELFIE_SIZE_BYTES": 10 * 1024 * 1024,
                "FACE_MATCH_THRESHOLD": 0.363,
                "FACE_SEARCH_RESULTS_TOKEN_TTL_SECONDS": 900,
                "CORS_ORIGINS": ["http://localhost:5173"],
            }
        )
        self.client = self.app.test_client()
        with self.app.app_context():
            db.create_all()
        csrf = self._csrf()
        registration = self.client.post(
            "/api/auth/register",
            json={
                "name": "Search Organizer",
                "email": "search@example.com",
                "password": "a-very-long-password",
            },
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(registration.status_code, 201)
        self.admin_id = registration.get_json()["admin"]["id"]
        event = self.client.post(
            "/api/events",
            json={"name": "Search Test Event"},
            headers={"X-CSRF-Token": self._csrf()},
        )
        self.assertEqual(event.status_code, 201)
        self.event_id = event.get_json()["event"]["id"]
        self.access_token = event.get_json()["access_token"]

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()
            db.engine.dispose()
        self.storage_dir.cleanup()

    def _csrf(self):
        return self.client.get("/api/auth/csrf").get_json()["csrf_token"]

    def _selfie(self, filename="selfie.png"):
        image = io.BytesIO()
        Image.new("RGB", (320, 240), (116, 139, 102)).save(image, format="PNG")
        image.seek(0)
        return image, filename

    def _enable_search(self):
        with self.app.app_context():
            event = db.session.get(Event, self.event_id)
            event.face_processing_consent_at = datetime.now(timezone.utc)
            event.face_processing_consent_admin_id = self.admin_id
            db.session.commit()

    @staticmethod
    def _face(vector=None):
        return DetectedFace(
            embedding=vector or [1.0] + [0.0] * 127,
            bounding_box={"x": 1, "y": 2, "width": 30, "height": 40},
            confidence=0.99,
        )

    def _search(self, consent=True, **extra_fields):
        data = {"selfie": self._selfie()}
        if consent:
            data["consent"] = "true"
        data.update(extra_fields)
        return self.client.post(
            f"/api/public/events/{self.access_token}/search",
            data=data,
            content_type="multipart/form-data",
        )

    def test_search_requires_event_consent_before_face_inference(self):
        engine = FakeFaceEngine([self._face()])
        self.app.extensions["face_recognition_engine"] = engine

        response = self._search()

        self.assertEqual(response.status_code, 409)
        self.assertEqual(engine.calls, 0)

    def test_search_requires_attendee_consent_and_exactly_one_face(self):
        self._enable_search()
        engine = FakeFaceEngine([])
        self.app.extensions["face_recognition_engine"] = engine

        without_consent = self._search(consent=False)
        self.assertEqual(without_consent.status_code, 400)
        self.assertEqual(engine.calls, 0)

        no_face = self._search()
        self.assertEqual(no_face.status_code, 422)
        self.assertFalse(engine.last_path.exists())

        engine.faces = [self._face(), self._face()]
        multiple_faces = self._search()
        self.assertEqual(multiple_faces.status_code, 422)
        self.assertEqual(engine.calls, 2)
        self.assertFalse(engine.last_path.exists())

    def test_results_are_paginated_and_signed_image_access_is_page_scoped(self):
        self._enable_search()
        with self.app.app_context():
            photos = []
            storage = self.app.extensions["image_storage"]
            for index in range(2):
                original_key = f"originals/{self.event_id}/photo-{index}.png"
                thumbnail_key = f"thumbnails/{self.event_id}/photo-{index}.jpg"
                original_path = storage.resolve(original_key)
                thumbnail_path = storage.resolve(thumbnail_key)
                original_path.parent.mkdir(parents=True, exist_ok=True)
                thumbnail_path.parent.mkdir(parents=True, exist_ok=True)
                Image.new("RGB", (32, 24), "white").save(original_path)
                Image.new("RGB", (32, 24), "white").save(thumbnail_path)
                photo = Photo(
                    event_id=self.event_id,
                    original_image_path=original_key,
                    thumbnail_path=thumbnail_key,
                    filename=f"event-photo-{index}.png",
                    processing_status="processed",
                    face_processing_status="processed",
                    face_count=1,
                )
                db.session.add(photo)
                photos.append(photo)
            db.session.commit()
            first_photo_id, second_photo_id = (photo.id for photo in photos)
            first_photo = SimpleNamespace(
                id=first_photo_id,
                filename=photos[0].filename,
                created_at=photos[0].created_at,
            )

        engine = FakeFaceEngine([self._face()])
        self.app.extensions["face_recognition_engine"] = engine
        with patch(
            "app.routes.search.find_event_photo_matches",
            return_value=(2, [(first_photo, 0.91)]),
        ) as search:
            response = self._search(per_page="1")

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["total"], 2)
        self.assertEqual(payload["pages"], 2)
        self.assertEqual(payload["results"][0]["id"], first_photo_id)
        self.assertEqual(payload["results"][0]["similarity"], 0.91)
        self.assertNotIn("embedding", payload["results"][0])
        search.assert_called_once_with(
            self.event_id, self._face().embedding, 0.363, 1, 1
        )

        thumbnail_url = payload["results"][0]["thumbnail_url"]
        thumbnail = self.client.get(f"/api{thumbnail_url}")
        self.assertEqual(thumbnail.status_code, 200)
        self.assertEqual(thumbnail.mimetype, "image/jpeg")
        thumbnail.close()

        unauthorized_photo = thumbnail_url.replace(
            f"/photos/{first_photo_id}/",
            f"/photos/{second_photo_id}/",
        )
        self.assertEqual(
            self.client.get(f"/api{unauthorized_photo}").status_code,
            404,
        )

        with self.app.app_context():
            event = db.session.get(Event, self.event_id)
            event.access_token_hash = "a" * 64
            db.session.commit()
        self.assertEqual(self.client.get(f"/api{thumbnail_url}").status_code, 404)

if __name__ == "__main__":
    unittest.main()
