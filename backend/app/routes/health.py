import logging

from flask import Blueprint, current_app, jsonify
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app import db

health_bp = Blueprint("health", __name__)
logger = logging.getLogger(__name__)


@health_bp.get("/health")
def health():
    try:
        result = db.session.execute(
            text(
                "SELECT EXISTS ("
                "SELECT 1 FROM pg_extension WHERE extname = 'vector'"
                ")"
            )
        ).scalar_one()
    except SQLAlchemyError:
        db.session.rollback()
        logger.exception("Health check could not connect to PostgreSQL")
        return (
            jsonify(
                {
                    "status": "unavailable",
                    "services": {
                        "api": "ok",
                        "database": "unavailable",
                        "pgvector": "unknown",
                        "redis": "unknown",
                    },
                }
            ),
            503,
        )

    try:
        with Redis.from_url(current_app.config["CELERY"]["broker_url"]) as redis:
            redis.ping()
    except RedisError:
        logger.exception("Health check could not connect to the Redis queue")
        redis_status = "unavailable"
    else:
        redis_status = "connected"

    vector_status = "ready" if result else "not_installed"
    is_ready = bool(result) and redis_status == "connected"
    return (
        jsonify(
            {
                "status": "ready" if is_ready else "degraded",
                "services": {
                    "api": "ok",
                    "database": "connected",
                    "pgvector": vector_status,
                    "redis": redis_status,
                },
            }
        ),
        200 if is_ready else 503,
    )
