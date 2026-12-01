import math

from flask import Flask, jsonify
from flask_cors import CORS
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy

from config import Config
from app.celery_support import init_celery
from app.services.image_storage import LocalImageStorage

db = SQLAlchemy()
migrate = Migrate()


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    if not app.config.get("SQLALCHEMY_DATABASE_URI"):
        raise RuntimeError(
            "DATABASE_URL is not set. Copy .env.example to .env and configure it."
        )
    if not app.config.get("SECRET_KEY"):
        raise RuntimeError(
            "SECRET_KEY is not set. Copy .env.example to .env and configure it."
        )
    threshold = app.config["FACE_MATCH_THRESHOLD"]
    if not math.isfinite(threshold) or not 0.0 <= threshold <= 1.0:
        raise RuntimeError("FACE_MATCH_THRESHOLD must be between 0 and 1.")

    db.init_app(app)
    migrate.init_app(app, db)
    init_celery(app)
    app.extensions["image_storage"] = LocalImageStorage(app.config["STORAGE_ROOT"])
    CORS(
        app,
        supports_credentials=True,
        resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}},
    )

    from app import models
    from app.routes.auth import auth_bp
    from app.routes.events import events_bp
    from app.routes.health import health_bp
    from app.routes.photos import photos_bp
    from app.routes.search import search_bp

    app.register_blueprint(auth_bp, url_prefix="/api/auth")
    app.register_blueprint(events_bp, url_prefix="/api")
    app.register_blueprint(photos_bp, url_prefix="/api")
    app.register_blueprint(search_bp, url_prefix="/api")
    app.register_blueprint(health_bp, url_prefix="/api")

    @app.after_request
    def set_security_headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.errorhandler(404)
    def not_found(_error):
        return jsonify({"error": "Resource not found."}), 404

    @app.errorhandler(413)
    def request_too_large(_error):
        return jsonify({"error": "Upload is too large. Send smaller batches of images."}), 413

    return app
