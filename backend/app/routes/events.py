import logging
import secrets
from datetime import date

from flask import Blueprint, current_app, g, jsonify, session
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from app import db
from app.models import Event, Photo
from app.services.event_access import (
    get_active_event_by_access_token,
    hash_access_token,
)
from app.utils.auth import csrf_protected, login_required
from app.utils.request_data import json_object

events_bp = Blueprint("events", __name__)
csrf_protected(events_bp)
logger = logging.getLogger(__name__)

EDITABLE_FIELDS = {"name", "description", "event_date", "is_active"}


def _access_token():
    return secrets.token_urlsafe(32)


def _event_date(value):
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ValueError
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError
    return parsed


def _apply_fields(event, data, creating=False):
    unknown_fields = data.keys() - EDITABLE_FIELDS
    if unknown_fields:
        return "Unexpected event field."
    if creating and "name" not in data:
        return "Event name is required."

    if "name" in data:
        name = data["name"]
        if not isinstance(name, str) or not name.strip():
            return "Event name is required."
        if len(name.strip()) > 160:
            return "Event name must be 160 characters or fewer."
        event.name = name.strip()

    if "description" in data:
        description = data["description"]
        if not isinstance(description, str) or len(description) > 5000:
            return "Description must be a string of 5,000 characters or fewer."
        event.description = description.strip()

    if "event_date" in data:
        try:
            event.event_date = _event_date(data["event_date"])
        except (TypeError, ValueError):
            return "Event date must use YYYY-MM-DD format."

    if "is_active" in data:
        if not isinstance(data["is_active"], bool):
            return "is_active must be a boolean."
        event.is_active = data["is_active"]

    return None


def _owned_event(event_id):
    return db.session.execute(
        select(Event).where(
            Event.id == event_id,
            Event.admin_id == g.current_admin.id,
        )
    ).scalar_one_or_none()


@events_bp.get("/events")
@login_required
def list_events():
    events = db.session.execute(
        select(Event)
        .where(Event.admin_id == g.current_admin.id)
        .order_by(Event.created_at.desc(), Event.id.desc())
    ).scalars()
    serialized = [event.to_dict() for event in events]
    photo_counts = dict(
        db.session.execute(
            select(Photo.processing_status, func.count())
            .join(Event, Photo.event_id == Event.id)
            .where(Event.admin_id == g.current_admin.id)
            .group_by(Photo.processing_status)
        ).all()
    )
    queued = photo_counts.get("queued", 0)
    processing = photo_counts.get("processing", 0)
    return jsonify(
        {
            "events": serialized,
            "summary": {
                "total_events": len(serialized),
                "active_events": sum(event["is_active"] for event in serialized),
                "total_photos": sum(photo_counts.values()),
                "processing_photos": queued + processing,
                "processed_photos": photo_counts.get("processed", 0),
                "failed_photos": photo_counts.get("failed", 0),
            },
        }
    )


@events_bp.post("/events")
@login_required
def create_event():
    data, error = json_object()
    if error:
        return error

    token = _access_token()
    event = Event(
        admin_id=g.current_admin.id,
        access_token_hash=hash_access_token(token),
    )
    error_message = _apply_fields(event, data, creating=True)
    if error_message:
        return jsonify({"error": error_message}), 400

    db.session.add(event)
    db.session.commit()
    return (
        jsonify(
            {
                "event": event.to_dict(),
                "access_token": token,
            }
        ),
        201,
    )


@events_bp.get("/events/<int:event_id>")
@login_required
def get_event(event_id):
    event = _owned_event(event_id)
    if event is None:
        return jsonify({"error": "Event not found."}), 404
    return jsonify({"event": event.to_dict()})


@events_bp.put("/events/<int:event_id>")
@login_required
def update_event(event_id):
    event = _owned_event(event_id)
    if event is None:
        return jsonify({"error": "Event not found."}), 404

    data, error = json_object()
    if error:
        return error
    error_message = _apply_fields(event, data)
    if error_message:
        return jsonify({"error": error_message}), 400

    db.session.commit()
    return jsonify({"event": event.to_dict()})


@events_bp.delete("/events/<int:event_id>")
@login_required
def delete_event(event_id):
    event = _owned_event(event_id)
    if event is None:
        return jsonify({"error": "Event not found."}), 404

    storage = current_app.extensions["image_storage"]
    keys = [
        key
        for photo in event.photos
        for key in (photo.original_image_path, photo.thumbnail_path)
        if key
    ]
    try:
        staged = storage.stage_deletions(keys)
    except OSError:
        logger.exception("Could not stage image files for event deletion %s", event.id)
        return jsonify({"error": "Could not remove the event's image files."}), 500

    db.session.delete(event)
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        try:
            storage.restore_deletions(staged)
        except OSError:
            logger.exception(
                "Could not restore files after failed deletion of event %s", event_id
            )
        logger.exception("Could not delete event %s", event_id)
        return jsonify({"error": "Could not delete the event."}), 500

    try:
        storage.discard_deletions(staged)
    except OSError:
        logger.exception("Event %s was deleted but storage cleanup failed", event_id)
        return (
            jsonify(
                {
                    "error": (
                        "The event was deleted, but stored files could not be fully "
                        "cleaned up. Contact the administrator."
                    )
                }
            ),
            500,
        )
    return jsonify({"message": "Event deleted."})


@events_bp.post("/events/<int:event_id>/access-link")
@login_required
def rotate_access_link(event_id):
    event = _owned_event(event_id)
    if event is None:
        return jsonify({"error": "Event not found."}), 404

    token = _access_token()
    event.access_token_hash = hash_access_token(token)
    db.session.commit()
    return jsonify({"access_token": token})


@events_bp.get("/public/events/<access_token>")
def public_event(access_token):
    event = get_active_event_by_access_token(access_token)
    if event is None:
        return jsonify({"error": "Event not found."}), 404
    return jsonify({"event": event.to_public_dict()})
