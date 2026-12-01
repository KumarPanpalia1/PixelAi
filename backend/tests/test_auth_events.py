import hashlib
import unittest

from app import create_app, db
from app.models import Event


class AuthAndEventTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-secret-key",
                "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                "SQLALCHEMY_ENGINE_OPTIONS": {},
                "CORS_ORIGINS": ["http://localhost:5173"],
            }
        )
        self.client = self.app.test_client()
        with self.app.app_context():
            db.create_all()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()

    def _csrf(self, client=None):
        response = (client or self.client).get("/api/auth/csrf")
        self.assertEqual(response.status_code, 200)
        return response.get_json()["csrf_token"]

    def _register(self, client=None, email="organizer@example.com"):
        client = client or self.client
        token = self._csrf(client)
        return client.post(
            "/api/auth/register",
            json={
                "name": "Event Organizer",
                "email": email,
                "password": "a-very-long-password",
            },
            headers={"X-CSRF-Token": token},
        )

    def _create_event(self, client=None, name="Launch night"):
        client = client or self.client
        token = self._csrf(client)
        return client.post(
            "/api/events",
            json={
                "name": name,
                "description": "A celebration for the community.",
                "event_date": "2026-10-24",
            },
            headers={"X-CSRF-Token": token},
        )

    def test_registration_requires_csrf_and_a_strong_password(self):
        response = self.client.post(
            "/api/auth/register",
            json={
                "name": "Organizer",
                "email": "organizer@example.com",
                "password": "short",
            },
        )
        self.assertEqual(response.status_code, 403)

        response = self._register()
        self.assertEqual(response.status_code, 201)
        self.assertNotIn("password_hash", response.get_json()["admin"])
        self.assertTrue(response.get_json()["csrf_token"])
        self.assertIn("HttpOnly", response.headers["Set-Cookie"])
        self.assertIn("SameSite=Lax", response.headers["Set-Cookie"])
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)

    def test_registration_rejects_duplicate_case_insensitive_email(self):
        self.assertEqual(self._register().status_code, 201)
        response = self._register(email="ORGANIZER@example.com")
        self.assertEqual(response.status_code, 409)

    def test_login_logout_and_generic_invalid_credentials(self):
        self.assertEqual(self._register().status_code, 201)
        self.assertEqual(self.client.post("/api/auth/logout", headers={"X-CSRF-Token": "invalid"}).status_code, 403)

        self.client.post(
            "/api/auth/logout",
            headers={"X-CSRF-Token": self._csrf()},
        )
        login = self.client.post(
            "/api/auth/login",
            json={
                "email": "organizer@example.com",
                "password": "incorrect-password",
            },
            headers={"X-CSRF-Token": self._csrf()},
        )
        self.assertEqual(login.status_code, 401)
        self.assertEqual(login.get_json()["error"], "Email or password is incorrect.")

        login = self.client.post(
            "/api/auth/login",
            json={
                "email": "ORGANIZER@example.com",
                "password": "a-very-long-password",
            },
            headers={"X-CSRF-Token": self._csrf()},
        )
        self.assertEqual(login.status_code, 200)
        self.assertEqual(self.client.post(
            "/api/auth/logout",
            headers={"X-CSRF-Token": login.get_json()["csrf_token"]},
        ).status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)

    def test_event_lifecycle_and_public_access_link_rotation(self):
        self.assertEqual(self._register().status_code, 201)
        created = self._create_event()
        self.assertEqual(created.status_code, 201)
        payload = created.get_json()
        event_id = payload["event"]["id"]
        access_token = payload["access_token"]
        self.assertNotIn("access_token_hash", payload["event"])
        with self.app.app_context():
            saved_event = db.session.get(Event, event_id)
            self.assertEqual(
                saved_event.access_token_hash,
                hashlib.sha256(access_token.encode("utf-8")).hexdigest(),
            )
            self.assertNotEqual(saved_event.access_token_hash, access_token)

        public = self.client.get(f"/api/public/events/{access_token}")
        self.assertEqual(public.status_code, 200)
        self.assertEqual(public.headers["Cache-Control"], "no-store")
        self.assertEqual(public.headers["Referrer-Policy"], "no-referrer")
        self.assertEqual(public.get_json()["event"]["name"], "Launch night")
        self.assertNotIn("id", public.get_json()["event"])
        self.assertNotIn("admin_id", public.get_json()["event"])

        update = self.client.put(
            f"/api/events/{event_id}",
            json={"name": "Updated launch night", "event_date": "2026-10-25"},
            headers={"X-CSRF-Token": self._csrf()},
        )
        self.assertEqual(update.status_code, 200)
        self.assertEqual(update.get_json()["event"]["event_date"], "2026-10-25")

        rotate = self.client.post(
            f"/api/events/{event_id}/access-link",
            headers={"X-CSRF-Token": self._csrf()},
        )
        new_token = rotate.get_json()["access_token"]
        self.assertNotEqual(access_token, new_token)
        self.assertEqual(self.client.get(f"/api/public/events/{access_token}").status_code, 404)
        self.assertEqual(self.client.get(f"/api/public/events/{new_token}").status_code, 200)

        pause = self.client.put(
            f"/api/events/{event_id}",
            json={"is_active": False},
            headers={"X-CSRF-Token": self._csrf()},
        )
        self.assertFalse(pause.get_json()["event"]["is_active"])
        self.assertEqual(self.client.get(f"/api/public/events/{new_token}").status_code, 404)

        delete = self.client.delete(
            f"/api/events/{event_id}",
            headers={"X-CSRF-Token": self._csrf()},
        )
        self.assertEqual(delete.status_code, 200)
        self.assertEqual(self.client.get(f"/api/events/{event_id}").status_code, 404)
        with self.app.app_context():
            self.assertEqual(db.session.query(Event).count(), 0)

    def test_events_are_isolated_between_admins(self):
        self.assertEqual(self._register().status_code, 201)
        created = self._create_event()
        event_id = created.get_json()["event"]["id"]

        other_client = self.app.test_client()
        self.assertEqual(self._register(other_client, "other@example.com").status_code, 201)
        self.assertEqual(other_client.get("/api/events").get_json()["events"], [])
        self.assertEqual(other_client.get(f"/api/events/{event_id}").status_code, 404)
        self.assertEqual(
            other_client.put(
                f"/api/events/{event_id}",
                json={"name": "Not yours"},
                headers={"X-CSRF-Token": self._csrf(other_client)},
            ).status_code,
            404,
        )

    def test_invalid_event_payloads_are_rejected(self):
        self.assertEqual(self._register().status_code, 201)
        bad_date = self.client.post(
            "/api/events",
            json={"name": "Bad date", "event_date": "20261024"},
            headers={"X-CSRF-Token": self._csrf()},
        )
        self.assertEqual(bad_date.status_code, 400)
        self.assertEqual(self.client.post("/api/events").status_code, 403)

    def test_admin_events_summary_does_not_invent_photo_counts(self):
        self.assertEqual(self._register().status_code, 201)
        self.assertEqual(self._create_event().status_code, 201)
        response = self.client.get("/api/events")
        self.assertEqual(
            response.get_json()["summary"],
            {
                "total_events": 1,
                "active_events": 1,
                "total_photos": 0,
                "processing_photos": 0,
                "processed_photos": 0,
                "failed_photos": 0,
            },
        )


if __name__ == "__main__":
    unittest.main()
