import unittest
from unittest.mock import patch

from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from app import create_app


class HealthRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-secret-key",
                "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                "CORS_ORIGINS": ["http://localhost:5173"],
            }
        )
        self.client = self.app.test_client()

    def test_reports_ready_when_database_and_pgvector_are_available(self):
        with self.app.app_context(), patch(
            "app.routes.health.db.session.execute"
        ) as execute, patch("app.routes.health.Redis.from_url") as redis_from_url:
            execute.return_value.scalar_one.return_value = True
            redis_from_url.return_value.__enter__.return_value.ping.return_value = True
            response = self.client.get("/api/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json()["services"],
            {
                "api": "ok",
                "database": "connected",
                "pgvector": "ready",
                "redis": "connected",
            },
        )

    def test_reports_degraded_when_pgvector_is_not_enabled(self):
        with self.app.app_context(), patch(
            "app.routes.health.db.session.execute"
        ) as execute, patch("app.routes.health.Redis.from_url") as redis_from_url:
            execute.return_value.scalar_one.return_value = False
            redis_from_url.return_value.__enter__.return_value.ping.return_value = True
            response = self.client.get("/api/health")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.get_json()["services"],
            {
                "api": "ok",
                "database": "connected",
                "pgvector": "not_installed",
                "redis": "connected",
            },
        )

    def test_reports_degraded_when_redis_queue_is_unavailable(self):
        with self.app.app_context(), patch(
            "app.routes.health.db.session.execute"
        ) as execute, patch(
            "app.routes.health.Redis.from_url"
        ) as redis_from_url:
            execute.return_value.scalar_one.return_value = True
            redis_from_url.return_value.__enter__.return_value.ping.side_effect = (
                RedisError("redis unavailable")
            )
            response = self.client.get("/api/health")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.get_json()["services"]["redis"], "unavailable")

    def test_reports_unavailable_when_database_connection_fails(self):
        with self.app.app_context(), patch(
            "app.routes.health.db.session.execute",
            side_effect=SQLAlchemyError("database unavailable"),
        ):
            response = self.client.get("/api/health")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.get_json()["services"],
            {
                "api": "ok",
                "database": "unavailable",
                "pgvector": "unknown",
                "redis": "unknown",
            },
        )


if __name__ == "__main__":
    unittest.main()
