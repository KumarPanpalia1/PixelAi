import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from redis.exceptions import RedisError

from app import create_app, db
from app.models import Event, FaceEmbedding, Photo
from app.services.face_recognition import DetectedFace
from app.services.image_storage import LocalImageStorage
from app.tasks.photos import process_photo


class PhotoUploadTests(unittest.TestCase):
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
                "MAX_PHOTO_UPLOADS": 20,
                "MAX_PHOTO_SIZE_BYTES": 10 * 1024 * 1024,
                "CORS_ORIGINS": ["http://localhost:5173"],
            }
        )
        self.client = self.app.test_client()
        with self.app.app_context():
            db.create_all()
        self._register()
        self.event_id = self._create_event()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()
            db.engine.dispose()
        self.storage_dir.cleanup()

    def _csrf(self):
        return self.client.get("/api/auth/csrf").get_json()["csrf_token"]

    def _register(self):
        self.client.get("/api/auth/csrf")
        self.client.post(
            "/api/auth/register",
            json={
                "name": "Photo Organizer",
                "email": "photos@example.com",
                "password": "a-very-long-password",
            },
            headers={"X-CSRF-Token": self._csrf()},
        )

    def _create_event(self):
        response = self.client.post(
            "/api/events",
            json={"name": "Photo Test Event"},
            headers={"X-CSRF-Token": self._csrf()},
        )
        self.assertEqual(response.status_code, 201)
        return response.get_json()["event"]["id"]

    @staticmethod
    def _png_bytes():
        buffer = io.BytesIO()
        Image.new("RGB", (800, 600), (116, 139, 102)).save(buffer, format="PNG")
        buffer.seek(0)
        return buffer

    def test_valid_images_are_saved_and_queued_with_private_paths(self):
        with patch("app.routes.photos.process_photo.delay") as enqueue:
            response = self.client.post(
                f"/api/events/{self.event_id}/photos",
                data={"photos": [(self._png_bytes(), "summer-fest.png")]},
                headers={"X-CSRF-Token": self._csrf()},
            )

        self.assertEqual(response.status_code, 202)
        photo = response.get_json()["photos"][0]
        self.assertEqual(photo["processing_status"], "queued")
        self.assertIsNone(photo["thumbnail_url"])
        self.assertNotIn("original_image_path", photo)
        enqueue.assert_called_once()

        with self.app.app_context():
            record = db.session.get(Photo, photo["id"])
            self.assertTrue(
                Path(self.storage_dir.name, record.original_image_path).is_file()
            )

    def test_invalid_content_is_rejected_even_when_filename_looks_like_jpeg(self):
        response = self.client.post(
            f"/api/events/{self.event_id}/photos",
            data={"photos": [(io.BytesIO(b"not an image"), "portrait.jpg")]},
            headers={"X-CSRF-Token": self._csrf()},
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["photos"], [])
        self.assertEqual(response.get_json()["rejected"][0]["filename"], "portrait.jpg")
        with self.app.app_context():
            self.assertEqual(db.session.query(Photo).count(), 0)

    def test_partial_batch_reports_invalid_files_and_queues_valid_images(self):
        with patch("app.routes.photos.process_photo.delay") as enqueue:
            response = self.client.post(
                f"/api/events/{self.event_id}/photos",
                data={
                    "photos": [
                        (self._png_bytes(), "valid.png"),
                        (io.BytesIO(b"not an image"), "invalid.png"),
                    ]
                },
                headers={"X-CSRF-Token": self._csrf()},
            )

        self.assertEqual(response.status_code, 207)
        self.assertEqual(len(response.get_json()["photos"]), 1)
        self.assertEqual(response.get_json()["rejected"][0]["filename"], "invalid.png")
        enqueue.assert_called_once()

    def test_queue_failure_is_reported_and_photo_can_be_retried(self):
        with patch(
            "app.routes.photos.process_photo.delay",
            side_effect=RedisError("queue unavailable"),
        ):
            response = self.client.post(
                f"/api/events/{self.event_id}/photos",
                data={"photos": [(self._png_bytes(), "queue-down.png")]},
                headers={"X-CSRF-Token": self._csrf()},
            )

        self.assertEqual(response.status_code, 207)
        photo = response.get_json()["photos"][0]
        self.assertEqual(photo["processing_status"], "failed")
        self.assertIn("Start Redis", photo["error_message"])

        with patch("app.routes.photos.process_photo.delay") as enqueue:
            retry = self.client.post(
                f"/api/photos/{photo['id']}/retry",
                headers={"X-CSRF-Token": self._csrf()},
            )
        self.assertEqual(retry.status_code, 202)
        enqueue.assert_called_once_with(photo["id"])

    def test_thumbnail_task_status_and_owner_protected_deletion(self):
        with patch("app.routes.photos.process_photo.delay"):
            uploaded = self.client.post(
                f"/api/events/{self.event_id}/photos",
                data={"photos": [(self._png_bytes(), "portrait.png")]},
                headers={"X-CSRF-Token": self._csrf()},
            )
        photo_id = uploaded.get_json()["photos"][0]["id"]

        with self.app.app_context():
            process_photo.run(photo_id)

        photos = self.client.get(f"/api/events/{self.event_id}/photos").get_json()
        photo = photos["photos"][0]
        self.assertEqual(photo["processing_status"], "processed")
        self.assertIsNone(photo["error_message"])
        self.assertEqual(photos["total"], 1)

        thumbnail = self.client.get(photo["thumbnail_url"])
        self.assertEqual(thumbnail.status_code, 200)
        self.assertEqual(thumbnail.mimetype, "image/jpeg")
        thumbnail.close()

        status = self.client.get(
            f"/api/events/{self.event_id}/processing-status"
        ).get_json()
        self.assertEqual(status["processed"], 1)
        self.assertEqual(status["pending"], 0)

        with self.app.app_context():
            record = db.session.get(Photo, photo_id)
            storage = self.app.extensions["image_storage"]
            original_path = storage.resolve(record.original_image_path)
            thumbnail_path = storage.resolve(record.thumbnail_path)

        deleted = self.client.delete(
            f"/api/photos/{photo_id}",
            headers={"X-CSRF-Token": self._csrf()},
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertFalse(original_path.exists())
        self.assertFalse(thumbnail_path.exists())
        self.assertEqual(
            self.client.get(f"/api/photos/{photo_id}/thumbnail").status_code,
            404,
        )

    def test_retry_failed_photo_requeues_and_event_deletion_removes_files(self):
        with patch("app.routes.photos.process_photo.delay"):
            uploaded = self.client.post(
                f"/api/events/{self.event_id}/photos",
                data={"photos": [(self._png_bytes(), "portrait.png")]},
                headers={"X-CSRF-Token": self._csrf()},
            )
        photo_id = uploaded.get_json()["photos"][0]["id"]
        with self.app.app_context():
            record = db.session.get(Photo, photo_id)
            record.processing_status = "failed"
            record.error_message = "Previous failure."
            db.session.commit()

        with patch("app.routes.photos.process_photo.delay") as enqueue:
            retry = self.client.post(
                f"/api/photos/{photo_id}/retry",
                headers={"X-CSRF-Token": self._csrf()},
            )
        self.assertEqual(retry.status_code, 202)
        self.assertEqual(retry.get_json()["photo"]["processing_status"], "queued")
        enqueue.assert_called_once_with(photo_id)

        with self.app.app_context():
            record = db.session.get(Photo, photo_id)
            original_path = Path(self.storage_dir.name, record.original_image_path)
            event = db.session.get(Event, self.event_id)
            original_key = event.photos[0].original_image_path
        storage = LocalImageStorage(self.storage_dir.name)

        deleted = self.client.delete(
            f"/api/events/{self.event_id}",
            headers={"X-CSRF-Token": self._csrf()},
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertFalse(original_path.exists())
        self.assertFalse(storage.resolve(original_key).exists())
        with self.app.app_context():
            self.assertEqual(db.session.query(Photo).count(), 0)

    def test_face_processing_requires_consent_and_revocation_deletes_embeddings(self):
        with patch("app.routes.photos.process_photo.delay") as enqueue:
            uploaded = self.client.post(
                f"/api/events/{self.event_id}/photos",
                data={"photos": [(self._png_bytes(), "consented.png")]},
                headers={"X-CSRF-Token": self._csrf()},
            )
        self.assertEqual(uploaded.status_code, 202)
        photo_id = uploaded.get_json()["photos"][0]["id"]

        pending_consent = self.client.post(
            f"/api/events/{self.event_id}/face-processing-consent",
            json={"consent": True},
            headers={"X-CSRF-Token": self._csrf()},
        )
        self.assertEqual(pending_consent.status_code, 409)

        with self.app.app_context():
            process_photo.run(photo_id)
        listed = self.client.get(
            f"/api/events/{self.event_id}/photos"
        ).get_json()["photos"][0]
        self.assertEqual(listed["face_processing_status"], "not_requested")
        self.assertNotIn("embedding", listed)

        with patch("app.routes.photos.process_photo.delay") as enqueue:
            consent = self.client.post(
                f"/api/events/{self.event_id}/face-processing-consent",
                json={"consent": True},
                headers={"X-CSRF-Token": self._csrf()},
            )
        self.assertEqual(consent.status_code, 202)
        self.assertTrue(consent.get_json()["face_processing_enabled"])
        enqueue.assert_called_once_with(photo_id)

        class FakeFaceEngine:
            def extract_faces(self, _image_path):
                return [
                    DetectedFace(
                        embedding=[1.0] + [0.0] * 127,
                        bounding_box={"x": 12, "y": 20, "width": 32, "height": 40},
                        confidence=0.98,
                    )
                ]

        with self.app.app_context():
            self.app.extensions["face_recognition_engine"] = FakeFaceEngine()
            process_photo.run(photo_id)
            photo = db.session.get(Photo, photo_id)
            self.assertEqual(photo.face_processing_status, "processed")
            self.assertEqual(photo.face_count, 1)
            self.assertEqual(db.session.query(FaceEmbedding).count(), 1)

        response = self.client.get(
            f"/api/events/{self.event_id}/photos"
        ).get_json()["photos"][0]
        self.assertEqual(response["face_count"], 1)
        self.assertNotIn("embedding", response)

        revoked = self.client.post(
            f"/api/events/{self.event_id}/face-processing-consent",
            json={"consent": False},
            headers={"X-CSRF-Token": self._csrf()},
        )
        self.assertEqual(revoked.status_code, 200)
        self.assertEqual(revoked.get_json()["deleted_embeddings"], 1)
        with self.app.app_context():
            photo = db.session.get(Photo, photo_id)
            self.assertEqual(photo.face_processing_status, "not_requested")
            self.assertEqual(photo.face_count, 0)
            self.assertEqual(db.session.query(FaceEmbedding).count(), 0)

        with patch("app.routes.photos.process_photo.delay"):
            consent_again = self.client.post(
                f"/api/events/{self.event_id}/face-processing-consent",
                json={"consent": True},
                headers={"X-CSRF-Token": self._csrf()},
            )
        self.assertEqual(consent_again.status_code, 202)

        class NoFaceEngine:
            def extract_faces(self, _image_path):
                return []

        with self.app.app_context():
            self.app.extensions["face_recognition_engine"] = NoFaceEngine()
            process_photo.run(photo_id)
            photo = db.session.get(Photo, photo_id)
            self.assertEqual(photo.face_processing_status, "processed")
            self.assertEqual(photo.face_count, 0)
            self.assertEqual(db.session.query(FaceEmbedding).count(), 0)


if __name__ == "__main__":
    unittest.main()
