import hashlib

from sqlalchemy import select

from app import db
from app.models import Event


def hash_access_token(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def get_active_event_by_access_token(token):
    if not isinstance(token, str) or len(token) > 128:
        return None
    return db.session.execute(
        select(Event).where(
            Event.access_token_hash == hash_access_token(token),
            Event.is_active.is_(True),
        )
    ).scalar_one_or_none()
