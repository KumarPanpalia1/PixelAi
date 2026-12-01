from datetime import datetime, timezone

from app import db

PHOTO_STATUSES = ("queued", "processing", "processed", "failed")
FACE_PROCESSING_STATUSES = (
    "not_requested",
    "queued",
    "processing",
    "processed",
    "failed",
)


class Photo(db.Model):
    __tablename__ = "photos"
    __table_args__ = (
        db.CheckConstraint(
            "processing_status IN ('queued', 'processing', 'processed', 'failed')",
            name="ck_photos_processing_status",
        ),
        db.CheckConstraint(
            "face_processing_status IN "
            "('not_requested', 'queued', 'processing', 'processed', 'failed')",
            name="ck_photos_face_processing_status",
        ),
        db.CheckConstraint(
            "face_count >= 0",
            name="ck_photos_face_count_nonnegative",
        ),
        db.Index(
            "ix_photos_event_status_created",
            "event_id",
            "processing_status",
            "created_at",
        ),
        db.Index(
            "ix_photos_event_face_status",
            "event_id",
            "face_processing_status",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(
        db.Integer,
        db.ForeignKey("events.id", ondelete="CASCADE"),
        nullable=False,
    )
    original_image_path = db.Column(db.String(512), nullable=False, unique=True)
    thumbnail_path = db.Column(db.String(512), nullable=True)
    filename = db.Column(db.String(255), nullable=False)
    processing_status = db.Column(
        db.String(20), nullable=False, default="queued"
    )
    error_message = db.Column(db.String(500), nullable=True)
    face_processing_status = db.Column(
        db.String(20),
        nullable=False,
        default="not_requested",
        server_default="not_requested",
    )
    face_count = db.Column(
        db.Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    face_error_message = db.Column(db.String(500), nullable=True)
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    event = db.relationship("Event", back_populates="photos")
    faces = db.relationship(
        "FaceEmbedding",
        back_populates="photo",
        cascade="all, delete-orphan",
    )

    def to_dict(self):
        return {
            "id": self.id,
            "filename": self.filename,
            "processing_status": self.processing_status,
            "error_message": self.error_message,
            "face_processing_status": self.face_processing_status,
            "face_count": self.face_count,
            "face_error_message": self.face_error_message,
            "thumbnail_url": (
                f"/api/photos/{self.id}/thumbnail" if self.thumbnail_path else None
            ),
            "created_at": self.created_at.isoformat(),
        }
