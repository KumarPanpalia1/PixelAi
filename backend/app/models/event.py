from datetime import datetime, timezone

from app import db


class Event(db.Model):
    __tablename__ = "events"
    __table_args__ = (
        db.Index("ix_events_admin_created", "admin_id", "created_at"),
    )

    id = db.Column(db.Integer, primary_key=True)
    admin_id = db.Column(
        db.Integer,
        db.ForeignKey("admins.id", ondelete="CASCADE"),
        nullable=False,
    )
    name = db.Column(db.String(160), nullable=False)
    description = db.Column(db.Text, nullable=False, default="")
    event_date = db.Column(db.Date, nullable=True)
    access_token_hash = db.Column(
        db.String(64), nullable=False, unique=True, index=True
    )
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    face_processing_consent_at = db.Column(
        db.DateTime(timezone=True), nullable=True
    )
    face_processing_consent_admin_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "admins.id",
            ondelete="SET NULL",
            name="fk_events_face_processing_consent_admin",
        ),
        nullable=True,
    )
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    admin = db.relationship(
        "Admin",
        back_populates="events",
        foreign_keys=[admin_id],
    )
    photos = db.relationship(
        "Photo",
        back_populates="event",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "event_date": self.event_date.isoformat() if self.event_date else None,
            "is_active": self.is_active,
            "face_processing_enabled": self.face_processing_consent_at is not None,
            "created_at": self.created_at.isoformat(),
        }

    def to_public_dict(self):
        return {
            "name": self.name,
            "description": self.description,
            "event_date": self.event_date.isoformat() if self.event_date else None,
            "face_search_available": self.face_processing_consent_at is not None,
        }
