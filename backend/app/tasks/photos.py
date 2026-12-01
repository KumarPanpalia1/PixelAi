import logging

from celery import shared_task
from flask import current_app
from PIL import Image, UnidentifiedImageError
from sqlalchemy import delete, select

from app import db
from app.models import Event, FaceEmbedding, Photo
from app.services.face_recognition import (
    FaceRecognitionError,
    get_face_recognition_engine,
)

logger = logging.getLogger(__name__)


@shared_task(
    name="app.tasks.photos.process_photo",
    acks_late=True,
    reject_on_worker_lost=True,
)
def process_photo(photo_id):
    photo = db.session.get(Photo, photo_id)
    if photo is None:
        return
    if (
        photo.processing_status not in {"queued", "processing"}
        and photo.face_processing_status not in {"queued", "processing"}
    ):
        return

    photo_processing = photo.processing_status in {"queued", "processing"}
    if photo_processing:
        photo.processing_status = "processing"
        photo.error_message = None

    event_id = photo.event_id
    event = db.session.get(Event, event_id)
    face_processing = (
        event is not None
        and event.face_processing_consent_at is not None
        and photo.face_processing_status in {"queued", "processing"}
    )
    if face_processing:
        photo.face_processing_status = "processing"
        photo.face_error_message = None
    db.session.commit()

    original_key = photo.original_image_path
    thumbnail_key = photo.thumbnail_path
    storage = current_app.extensions["image_storage"]

    try:
        if not thumbnail_key:
            thumbnail_key = storage.create_thumbnail(
                original_key, event_id, photo_id
            )
    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        OSError,
        UnidentifiedImageError,
        ValueError,
    ):
        logger.exception("Photo thumbnail processing failed for photo %s", photo_id)
        db.session.expire_all()
        photo = db.session.get(Photo, photo_id)
        if photo is not None:
            photo.processing_status = "failed"
            photo.error_message = (
                "Thumbnail processing failed. Retry this photo to try again."
            )
            if face_processing:
                photo.face_processing_status = "failed"
                photo.face_error_message = (
                    "Face processing could not run because the photo could not be decoded."
                )
            db.session.commit()
        return

    detected_faces = None
    if face_processing:
        try:
            detected_faces = get_face_recognition_engine(current_app).extract_faces(
                storage.resolve(original_key)
            )
        except FaceRecognitionError:
            logger.exception("Face processing failed for photo %s", photo_id)

    db.session.expire_all()
    photo = db.session.get(Photo, photo_id)
    if photo is None:
        if thumbnail_key:
            storage.delete_file(thumbnail_key)
        return

    photo.thumbnail_path = thumbnail_key
    photo.processing_status = "processed"
    photo.error_message = None

    event = db.session.execute(
        select(Event)
        .where(Event.id == event_id)
        .with_for_update()
    ).scalar_one_or_none()
    consent_is_active = (
        event is not None and event.face_processing_consent_at is not None
    )

    if detected_faces is not None and consent_is_active:
        db.session.execute(
            delete(FaceEmbedding).where(FaceEmbedding.photo_id == photo.id)
        )
        for face_index, face in enumerate(detected_faces):
            db.session.add(
                FaceEmbedding(
                    photo_id=photo.id,
                    embedding=face.embedding,
                    bounding_box=face.bounding_box,
                    confidence=face.confidence,
                    face_index=face_index,
                )
            )
        photo.face_processing_status = "processed"
        photo.face_count = len(detected_faces)
        photo.face_error_message = None
    elif not consent_is_active:
        db.session.execute(
            delete(FaceEmbedding).where(FaceEmbedding.photo_id == photo.id)
        )
        photo.face_processing_status = "not_requested"
        photo.face_count = 0
        photo.face_error_message = None
    elif face_processing:
        photo.face_processing_status = "failed"
        photo.face_error_message = (
            "Face processing failed. Check the original photo and model setup, "
            "then retry."
        )

    db.session.commit()
