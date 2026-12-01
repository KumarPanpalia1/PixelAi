from itsdangerous import BadSignature, URLSafeTimedSerializer
from sqlalchemy import func, select

from app import db
from app.models import FaceEmbedding, Photo

RESULT_TOKEN_SALT = "pixelai-face-search-results-v1"
RESULT_TOKEN_PURPOSE = "face-search-results"


def find_event_photo_matches(event_id, embedding, threshold, page, per_page):
    distance = FaceEmbedding.embedding.cosine_distance(embedding)
    matches = (
        select(
            FaceEmbedding.photo_id.label("photo_id"),
            func.min(distance).label("distance"),
        )
        .join(Photo, Photo.id == FaceEmbedding.photo_id)
        .where(
            Photo.event_id == event_id,
            Photo.processing_status == "processed",
            Photo.face_processing_status == "processed",
        )
        .group_by(FaceEmbedding.photo_id)
        .having(func.min(distance) <= 1.0 - threshold)
        .subquery()
    )
    total = db.session.scalar(select(func.count()).select_from(matches)) or 0
    rows = db.session.execute(
        select(Photo, matches.c.distance)
        .join(matches, matches.c.photo_id == Photo.id)
        .order_by(matches.c.distance.asc(), Photo.id.asc())
        .offset((page - 1) * per_page)
        .limit(per_page)
    ).all()
    results = [
        (photo, min(1.0, max(0.0, 1.0 - float(distance))))
        for photo, distance in rows
    ]
    return total, results


def create_result_access_token(secret_key, event_id, event_access_hash, photo_ids):
    serializer = URLSafeTimedSerializer(secret_key, salt=RESULT_TOKEN_SALT)
    return serializer.dumps(
        {
            "purpose": RESULT_TOKEN_PURPOSE,
            "event_id": event_id,
            "event_access_hash": event_access_hash,
            "photo_ids": photo_ids,
        }
    )


def read_result_access_token(secret_key, token, max_age):
    serializer = URLSafeTimedSerializer(secret_key, salt=RESULT_TOKEN_SALT)
    try:
        payload = serializer.loads(token, max_age=max_age)
    except BadSignature:
        return None

    if (
        not isinstance(payload, dict)
        or payload.get("purpose") != RESULT_TOKEN_PURPOSE
        or type(payload.get("event_id")) is not int
        or payload["event_id"] < 1
        or not isinstance(payload.get("event_access_hash"), str)
        or len(payload["event_access_hash"]) != 64
        or not isinstance(payload.get("photo_ids"), list)
        or any(
            type(photo_id) is not int or photo_id < 1
            for photo_id in payload["photo_ids"]
        )
        or len(set(payload["photo_ids"])) != len(payload["photo_ids"])
    ):
        return None
    return {
        "event_id": payload["event_id"],
        "event_access_hash": payload["event_access_hash"],
        "photo_ids": payload["photo_ids"],
    }
