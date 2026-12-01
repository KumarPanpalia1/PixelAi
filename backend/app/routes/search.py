import logging
import math
import tempfile
from pathlib import Path

from flask import Blueprint, current_app, jsonify, request, send_file
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.utils import secure_filename

from app import db
from app.models import Event, Photo
from app.services.event_access import get_active_event_by_access_token
from app.services.face_recognition import (
    FaceRecognitionError,
    get_face_recognition_engine,
)
from app.services.face_search import (
    create_result_access_token,
    find_event_photo_matches,
    read_result_access_token,
)
from app.services.image_storage import ImageValidationError, inspect_image_upload

search_bp = Blueprint("search", __name__)
logger = logging.getLogger(__name__)
RESULTS_PER_PAGE = 24
MAX_RESULTS_PER_PAGE = 50


def _pagination():
    if set(request.form.keys()) - {"consent", "page", "per_page"}:
        return None, None
    if request.form.getlist("consent") != ["true"]:
        return None, None

    values = {}
    for key, default in (("page", 1), ("per_page", RESULTS_PER_PAGE)):
        supplied = request.form.getlist(key)
        if len(supplied) > 1:
            return None, None
        try:
            values[key] = int(supplied[0]) if supplied else default
        except ValueError:
            return None, None

    if (
        values["page"] < 1
        or values["per_page"] < 1
        or values["per_page"] > MAX_RESULTS_PER_PAGE
    ):
        return None, None
    return values["page"], values["per_page"]


@search_bp.post("/public/events/<access_token>/search")
def search_event_photos(access_token):
    event = get_active_event_by_access_token(access_token)
    if event is None:
        return jsonify({"error": "Event not found."}), 404
    if event.face_processing_consent_at is None:
        return (
            jsonify({"error": "Photo search is not enabled for this event yet."}),
            409,
        )

    if set(request.files.keys()) != {"selfie"}:
        return jsonify({"error": "Upload exactly one selfie image."}), 400
    uploads = request.files.getlist("selfie")
    if len(uploads) != 1:
        return jsonify({"error": "Upload exactly one selfie image."}), 400

    page, per_page = _pagination()
    if page is None:
        return (
            jsonify(
                {
                    "error": (
                        "Confirm consent and provide valid page and per_page values."
                    )
                }
            ),
            400,
        )

    upload = uploads[0]
    try:
        metadata = inspect_image_upload(
            upload, current_app.config["MAX_SELFIE_SIZE_BYTES"]
        )
    except ImageValidationError as error:
        return jsonify({"error": str(error)}), 400

    try:
        with tempfile.TemporaryDirectory(prefix="pixelai-selfie-") as directory:
            selfie_path = Path(directory) / (
                "selfie" + metadata["extension"]
            )
            upload.stream.seek(0)
            upload.save(selfie_path)
            detected_faces = get_face_recognition_engine(current_app).extract_faces(
                selfie_path
            )
    except FaceRecognitionError:
        logger.exception("Selfie face recognition failed for event %s", event.id)
        return (
            jsonify({"error": "Face search is temporarily unavailable. Try again."}),
            503,
        )
    except OSError:
        logger.exception("Could not temporarily process a selfie for event %s", event.id)
        return (
            jsonify({"error": "Face search is temporarily unavailable. Try again."}),
            503,
        )

    if not detected_faces:
        return (
            jsonify(
                {
                    "error": (
                        "No face was detected. Try a clear selfie with one face visible."
                    )
                }
            ),
            422,
        )
    if len(detected_faces) != 1:
        return (
            jsonify(
                {
                    "error": (
                        "The selfie must contain exactly one visible face. "
                        "Try a photo with only you in frame."
                    )
                }
            ),
            422,
        )

    try:
        total, matches = find_event_photo_matches(
            event.id,
            detected_faces[0].embedding,
            current_app.config["FACE_MATCH_THRESHOLD"],
            page,
            per_page,
        )
    except SQLAlchemyError:
        db.session.rollback()
        logger.exception("Could not search face embeddings for event %s", event.id)
        return jsonify({"error": "Could not search photos. Please try again."}), 503

    result_token = (
        create_result_access_token(
            current_app.config["SECRET_KEY"],
            event.id,
            event.access_token_hash,
            [photo.id for photo, _ in matches],
        )
        if matches
        else None
    )
    results = []
    for photo, similarity in matches:
        base_url = (
            f"/public/search-results/{result_token}/photos/{photo.id}"
        )
        results.append(
            {
                "id": photo.id,
                "filename": secure_filename(photo.filename) or "event-photo",
                "created_at": photo.created_at.isoformat(),
                "similarity": round(similarity, 4),
                "thumbnail_url": f"{base_url}/thumbnail",
            }
        )

    return jsonify(
        {
            "results": results,
            "total": total,
            "page": page,
            "per_page": per_page,
            "pages": math.ceil(total / per_page) if total else 0,
            "results_token_expires_in": (
                current_app.config["FACE_SEARCH_RESULTS_TOKEN_TTL_SECONDS"]
                if result_token
                else 0
            ),
        }
    )


def _authorized_result_photo(result_token, photo_id):
    access = read_result_access_token(
        current_app.config["SECRET_KEY"],
        result_token,
        current_app.config["FACE_SEARCH_RESULTS_TOKEN_TTL_SECONDS"],
    )
    if access is None or photo_id not in access["photo_ids"]:
        return None

    event = db.session.get(Event, access["event_id"])
    if (
        event is None
        or not event.is_active
        or event.face_processing_consent_at is None
        or event.access_token_hash != access["event_access_hash"]
    ):
        return None
    return db.session.execute(
        select(Photo).where(
            Photo.id == photo_id,
            Photo.event_id == event.id,
            Photo.processing_status == "processed",
        )
    ).scalar_one_or_none()


@search_bp.get(
    "/public/search-results/<result_token>/photos/<int:photo_id>/thumbnail"
)
def get_search_result_thumbnail(result_token, photo_id):
    photo = _authorized_result_photo(result_token, photo_id)
    if photo is None or not photo.thumbnail_path:
        return jsonify({"error": "Photo not found."}), 404

    path = current_app.extensions["image_storage"].resolve(photo.thumbnail_path)
    if not path.is_file():
        return jsonify({"error": "Photo not found."}), 404
    return send_file(path, mimetype="image/jpeg", conditional=True, max_age=0)
