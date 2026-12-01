import re
import secrets

from flask import Blueprint, g, jsonify, session
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from app import db
from app.models import Admin
from app.utils.auth import csrf_protected, login_required
from app.utils.request_data import json_object

auth_bp = Blueprint("auth", __name__)
csrf_protected(auth_bp)

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _new_csrf_token():
    token = secrets.token_urlsafe(32)
    session["csrf_token"] = token
    session.permanent = True
    return token


def _valid_credentials(data, include_name=False):
    email = data.get("email")
    password = data.get("password")
    name = data.get("name") if include_name else None

    if not isinstance(email, str) or not EMAIL_PATTERN.fullmatch(email.strip()):
        return None, None, None, (
            jsonify({"error": "Enter a valid email address."}),
            400,
        )
    email = email.strip().casefold()
    if len(email) > 254:
        return None, None, None, (
            jsonify({"error": "Email address is too long."}),
            400,
        )
    if not isinstance(password, str):
        return None, None, None, (
            jsonify({"error": "Password is required."}),
            400,
        )
    if len(password) > 1024:
        return None, None, None, (
            jsonify({"error": "Password must be 1,024 characters or fewer."}),
            400,
        )
    if include_name:
        if not isinstance(name, str) or not name.strip():
            return None, None, None, (
                jsonify({"error": "Name is required."}),
                400,
            )
        name = name.strip()
        if len(name) > 100:
            return None, None, None, (
                jsonify({"error": "Name must be 100 characters or fewer."}),
                400,
            )
        if len(password) < 12:
            return None, None, None, (
                jsonify({"error": "Password must be at least 12 characters."}),
                400,
            )
    return email, password, name, None


@auth_bp.get("/csrf")
def csrf():
    token = session.get("csrf_token") or _new_csrf_token()
    return jsonify({"csrf_token": token})


@auth_bp.post("/register")
def register():
    data, error = json_object()
    if error:
        return error

    email, password, name, error = _valid_credentials(data, include_name=True)
    if error:
        return error

    admin = Admin(name=name, email=email, password_hash=generate_password_hash(password))
    db.session.add(admin)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "An account with this email already exists."}), 409

    session.clear()
    session["admin_id"] = admin.id
    csrf_token = _new_csrf_token()
    return jsonify({"admin": admin.to_dict(), "csrf_token": csrf_token}), 201


@auth_bp.post("/login")
def login():
    data, error = json_object()
    if error:
        return error

    email, password, _, error = _valid_credentials(data)
    if error:
        return error

    admin = db.session.execute(
        select(Admin).where(Admin.email == email)
    ).scalar_one_or_none()
    if not admin or not check_password_hash(admin.password_hash, password):
        return jsonify({"error": "Email or password is incorrect."}), 401

    session.clear()
    session["admin_id"] = admin.id
    csrf_token = _new_csrf_token()
    return jsonify({"admin": admin.to_dict(), "csrf_token": csrf_token})


@auth_bp.get("/me")
@login_required
def me():
    return jsonify({"admin": g.current_admin.to_dict()})


@auth_bp.post("/logout")
@login_required
def logout():
    session.clear()
    return jsonify({"message": "Logged out."})
