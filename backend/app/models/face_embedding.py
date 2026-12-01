from datetime import datetime, timezone

from pgvector.sqlalchemy import Vector

from app import db

FACE_EMBEDDING_DIMENSION = 128


class FaceEmbedding(db.Model):
    __tablename__ = "face_embeddings"
    __table_args__ = (
        db.UniqueConstraint("photo_id", "face_index", name="uq_face_photo_index"),
        db.Index(
            "ix_face_embeddings_embedding_cosine",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    photo_id = db.Column(
        db.Integer,
        db.ForeignKey("photos.id", ondelete="CASCADE"),
        nullable=False,
    )
    embedding = db.Column(Vector(FACE_EMBEDDING_DIMENSION), nullable=False)
    bounding_box = db.Column(db.JSON, nullable=False)
    confidence = db.Column(db.Float, nullable=False)
    face_index = db.Column(db.Integer, nullable=False)
    created_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    photo = db.relationship("Photo", back_populates="faces")
