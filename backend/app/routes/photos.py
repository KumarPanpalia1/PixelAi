import logging
import math
from datetime import datetime, timezone

from celery.exceptions import CeleryError
from flask import Blueprint, current_app, g, jsonify, request, send_file
from kombu.exceptions import OperationalError
from PIL import Image, UnidentifiedImageError
from redis.exceptions import RedisError
from sqlalchemy import delete, func, select
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.utils import secure_filename

from app import db
from app.models import Event, FaceEmbedding, Photo
from app.services.image_storage import ImageValidationError, inspect_image_upload
from app.tasks.photos import process_photo
from app.utils.auth import csrf_protected, login_required
from app.utils.request_data import json_object

photos_bp = Blueprint("photos", __name__)
csrf_protected(photos_bp)
logger = logging.getLogger(__name__)

QUEUE_ERRORS = (CeleryError, OperationalError, RedisError, OSError)


def _safe_filename(filename):
    return secure_filename(filename or "")[:255] or "unnamed file"


def _owned_event(event_id):
    return db.session.execute(
        select(Event).where(
            Event.id == event_id,
            Event.admin_id == g.current_admin.id,
        )
    ).scalar_one_or_none()


def _owned_photo(photo_id):
    return db.session.execute(
        select(Photo)
        .join(Event, Photo.event_id == Event.id)
        .where(
            Photo.id == photo_id,
            Event.admin_id == g.current_admin.id,
        )
    ).scalar_one_or_none()


def _enqueue(photo):
    try:
        process_photo.delay(photo.id)
    except QUEUE_ERRORS:
        logger.exception("Could not enqueue image processing for photo %s", photo.id)
        message = "Processing queue is unavailable. Start Redis and retry this photo."
        if photo.processing_status in {"queued", "processing"}:
            photo.processing_status = "failed"
            photo.error_message = message
        if photo.face_processing_status in {"queued", "processing"}:
            photo.face_processing_status = "failed"
            photo.face_error_message = message
        return False
    return True


def _restore_after_failed_commit(storage, staged, photo_id=None):
    try:
        storage.restore_deletions(staged)
    except OSError:
        logger.exception(
            "Could not restore files after a failed photo deletion for photo %s",
            photo_id,
        )


@photos_bp.post("/events/<int:event_id>/photos")
@login_required
def upload_photos(event_id):
    event = _owned_event(event_id)
    if event is None:
        return jsonify({"error": "Event not found."}), 404

    uploads = request.files.getlist("photos")
    if not uploads:
        return jsonify({"error": "Choose at least one image to upload."}), 400
    if len(uploads) > current_app.config["MAX_PHOTO_UPLOADS"]:
        return (
            jsonify(
                {
                    "error": (
                        f"Upload at most {current_app.config['MAX_PHOTO_UPLOADS']} "
                        "photos per batch."
                    )
                }
            ),
            413,
        )

    accepted_uploads = []
    rejected = []
    for upload in uploads:
        filename = _safe_filename(upload.filename)
        try:
            metadata = inspect_image_upload(
                upload, current_app.config["MAX_PHOTO_SIZE_BYTES"]
            )
        except ImageValidationError as error:
            rejected.append({"filename": filename, "error": str(error)})
            continue
        accepted_uploads.append((upload, metadata))

    if not accepted_uploads:
        return (
            jsonify(
                {
                    "photos": [],
                    "rejected": rejected,
                    "message": "No supported images were uploaded.",
                }
            ),
            400,
        )

    storage = current_app.extensions["image_storage"]
    photos = []
    stored_keys = []
    for upload, metadata in accepted_uploads:
        try:
            original_key = storage.save_original(
                upload, event.id, metadata["extension"]
            )
        except OSError:
            logger.exception(
                "Could not store an uploaded image for event %s", event.id
            )
            rejected.append(
                {
                    "filename": metadata["filename"],
                    "error": "Could not store this image. Please try again.",
                }
            )
            continue

        stored_keys.append(original_key)
        photos.append(
            Photo(
                event_id=event.id,
                original_image_path=original_key,
                filename=metadata["filename"],
                processing_status="queued",
                face_processing_status=(
                    "queued"
                    if event.face_processing_consent_at is not None
                    else "not_requested"
                ),
            )
        )
        db.session.add(photos[-1])

    if not photos:
        return (
            jsonify(
                {
                    "photos": [],
                    "rejected": rejected,
                    "message": "No images could be stored.",
                }
            ),
            500,
        )

    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        for key in stored_keys:
            try:
                storage.delete_file(key)
            except OSError:
                logger.exception("Could not clean up an image after a database error")
        logger.exception("Could not save uploaded photo records for event %s", event.id)
        return jsonify({"error": "Could not save the uploaded photos."}), 500

    enqueue_failures = 0
    for photo in photos:
        if not _enqueue(photo):
            enqueue_failures += 1
    if enqueue_failures:
        db.session.commit()

    return (
        jsonify(
            {
                "photos": [photo.to_dict() for photo in photos],
                "rejected": rejected,
                "message": (
                    "Some images could not be uploaded or queued."
                    if rejected or enqueue_failures
                    else "Images uploaded and queued for processing."
                ),
            }
        ),
        207 if rejected or enqueue_failures else 202,
    )


@photos_bp.post("/events/<int:event_id>/face-processing-consent")
@login_required
def set_face_processing_consent(event_id):
    data, error = json_object()
    if error:
        return error
    if set(data) != {"consent"} or not isinstance(data["consent"], bool):
        return jsonify({"error": "Provide a boolean consent value."}), 400

    event = db.session.execute(
        select(Event)
        .where(
            Event.id == event_id,
            Event.admin_id == g.current_admin.id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if event is None:
        return jsonify({"error": "Event not found."}), 404

    if data["consent"]:
        if event.face_processing_consent_at is not None:
            return jsonify({"face_processing_enabled": True, "queued": 0}), 200

        pending_photos = db.session.scalar(
            select(func.count())
            .select_from(Photo)
            .where(
                Photo.event_id == event.id,
                Photo.processing_status.in_(("queued", "processing")),
            )
        )
        if pending_photos:
            return (
                jsonify(
                    {
                        "error": (
                            "Wait for current photo processing to finish before "
                            "enabling face processing."
                        )
                    }
                ),
                409,
            )

        event.face_processing_consent_at = datetime.now(timezone.utc)
        event.face_processing_consent_admin_id = g.current_admin.id
        photos = db.session.execute(
            select(Photo).where(
                Photo.event_id == event.id,
                Photo.processing_status == "processed",
                Photo.face_processing_status == "not_requested",
            )
        ).scalars().all()
        for photo in photos:
            photo.face_processing_status = "queued"
            photo.face_error_message = None
        db.session.commit()

        enqueue_failures = sum(not _enqueue(photo) for photo in photos)
        if enqueue_failures:
            db.session.commit()
        return (
            jsonify(
                {
                    "face_processing_enabled": True,
                    "queued": len(photos) - enqueue_failures,
                    "failed": enqueue_failures,
                }
            ),
            202 if photos else 200,
        )

    if event.face_processing_consent_at is None:
        return jsonify({"face_processing_enabled": False, "deleted_embeddings": 0}), 200

    photo_ids = select(Photo.id).where(Photo.event_id == event.id)
    deleted_embeddings = db.session.execute(
        delete(FaceEmbedding).where(FaceEmbedding.photo_id.in_(photo_ids))
    ).rowcount
    photos = db.session.execute(
        select(Photo).where(Photo.event_id == event.id)
    ).scalars()
    for photo in photos:
        photo.face_processing_status = "not_requested"
        photo.face_count = 0
        photo.face_error_message = None
    event.face_processing_consent_at = None
    event.face_processing_consent_admin_id = None
    db.session.commit()
    return jsonify(
        {
            "face_processing_enabled": False,
            "deleted_embeddings": deleted_embeddings or 0,
        }
    )


@photos_bp.get("/events/<int:event_id>/photos")
@login_required
def list_photos(event_id):
    event = _owned_event(event_id)
    if event is None:
        return jsonify({"error": "Event not found."}), 404

    try:
        page = int(request.args.get("page", "1"))
        per_page = int(request.args.get("per_page", "24"))
    except ValueError:
        return jsonify({"error": "page and per_page must be integers."}), 400
    if page < 1 or per_page < 1 or per_page > 50:
        return jsonify({"error": "page must be positive and per_page must be 1–50."}), 400

    base_query = select(Photo).where(Photo.event_id == event.id)
    total = db.session.scalar(
        select(func.count()).select_from(base_query.subquery())
    )
    photos = db.session.execute(
        base_query
        .order_by(Photo.created_at.desc(), Photo.id.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
    ).scalars()
    return jsonify(
        {
            "photos": [photo.to_dict() for photo in photos],
            "page": page,
            "per_page": per_page,
            "total": total,
            "pages": math.ceil(total / per_page) if total else 0,
        }
    )


@photos_bp.get("/events/<int:event_id>/processing-status")
@login_required
def processing_status(event_id):
    event = _owned_event(event_id)
    if event is None:
        return jsonify({"error": "Event not found."}), 404

    counts = dict(
        db.session.execute(
            select(Photo.processing_status, func.count())
            .where(Photo.event_id == event.id)
            .group_by(Photo.processing_status)
        ).all()
    )
    queued = counts.get("queued", 0)
    processing = counts.get("processing", 0)
    processed = counts.get("processed", 0)
    failed = counts.get("failed", 0)
    face_counts = dict(
        db.session.execute(
            select(Photo.face_processing_status, func.count())
            .where(Photo.event_id == event.id)
            .group_by(Photo.face_processing_status)
        ).all()
    )
    face_queued = face_counts.get("queued", 0)
    face_processing = face_counts.get("processing", 0)
    return jsonify(
        {
            "total": queued + processing + processed + failed,
            "queued": queued,
            "processing": processing,
            "pending": queued + processing,
            "processed": processed,
            "failed": failed,
            "faces_queued": face_queued,
            "faces_processing": face_processing,
            "faces_pending": face_queued + face_processing,
            "faces_processed": face_counts.get("processed", 0),
            "faces_failed": face_counts.get("failed", 0),
        }
    )


@photos_bp.get("/photos/<int:photo_id>/thumbnail")
@login_required
def get_thumbnail(photo_id):
    photo = _owned_photo(photo_id)
    if photo is None or not photo.thumbnail_path:
        return jsonify({"error": "Thumbnail not found."}), 404

    path = current_app.extensions["image_storage"].resolve(photo.thumbnail_path)
    if not path.is_file():
        return jsonify({"error": "Thumbnail not found."}), 404
    return send_file(path, mimetype="image/jpeg", conditional=True, max_age=0)


@photos_bp.post("/photos/<int:photo_id>/retry")
@login_required
def retry_photo(photo_id):
    photo = _owned_photo(photo_id)
    if photo is None:
        return jsonify({"error": "Photo not found."}), 404
    if (
        photo.processing_status != "failed"
        and photo.face_processing_status != "failed"
    ):
        return jsonify({"error": "Only failed photos can be retried."}), 409

    original = current_app.extensions["image_storage"].resolve(
        photo.original_image_path
    )
    if not original.is_file():
        return jsonify({"error": "The original image is missing from local storage."}), 409

    if photo.processing_status == "failed":
        photo.processing_status = "queued"
        photo.error_message = None
    if (
        photo.event.face_processing_consent_at is not None
        and photo.face_processing_status != "processed"
    ):
        photo.face_processing_status = "queued"
        photo.face_error_message = None
    db.session.commit()
    if not _enqueue(photo):
        db.session.commit()
        return (
            jsonify(
                {
                    "error": (
                        photo.error_message
                        or photo.face_error_message
                        or "Could not queue photo processing."
                    ),
                    "photo": photo.to_dict(),
                }
            ),
            503,
        )
    return jsonify({"photo": photo.to_dict()}), 202


@photos_bp.delete("/photos/<int:photo_id>")
@login_required
def delete_photo(photo_id):
    photo = _owned_photo(photo_id)
    if photo is None:
        return jsonify({"error": "Photo not found."}), 404

    storage = current_app.extensions["image_storage"]
    try:
        staged = storage.stage_deletions(
            [photo.original_image_path, photo.thumbnail_path]
        )
    except OSError:
        logger.exception("Could not stage files for photo deletion %s", photo.id)
        return jsonify({"error": "Could not remove the photo files."}), 500

    db.session.delete(photo)
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        _restore_after_failed_commit(storage, staged, photo.id)
        logger.exception("Could not delete photo record %s", photo.id)
        return jsonify({"error": "Could not delete the photo."}), 500

    try:
        storage.discard_deletions(staged)
    except OSError:
        logger.exception("Photo %s was deleted but storage cleanup failed", photo_id)
        return (
            jsonify(
                {
                    "error": (
                        "The photo record was deleted, but a stored file could not "
                        "be cleaned up. Contact the administrator."
                    )
                }
            ),
            500,
        )
    return jsonify({"message": "Photo deleted."})
