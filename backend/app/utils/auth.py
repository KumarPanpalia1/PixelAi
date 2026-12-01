import hmac
from functools import wraps

from flask import g, jsonify, request, session
from sqlalchemy import select

from app import db
from app.models import Admin


def csrf_protected(blueprint):
    @blueprint.before_request
    def validate_csrf_token():
        if request.method in {"GET", "HEAD", "OPTIONS"}:
            return None

        expected = session.get("csrf_token")
        provided = request.headers.get("X-CSRF-Token", "")
        if not expected or not provided or not hmac.compare_digest(expected, provided):
            return jsonify({"error": "Invalid or missing CSRF token."}), 403
        return None


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        admin_id = session.get("admin_id")
        if not isinstance(admin_id, int):
            return jsonify({"error": "Authentication required."}), 401

        admin = db.session.execute(
            select(Admin).where(Admin.id == admin_id)
        ).scalar_one_or_none()
        if admin is None:
            session.clear()
            return jsonify({"error": "Authentication required."}), 401

        g.current_admin = admin
        return view(*args, **kwargs)

    return wrapped
