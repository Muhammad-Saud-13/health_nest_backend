from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Identity,
    Index,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamp


class Classification(Base):
    __tablename__ = "classifications"
    __table_args__ = (
        CheckConstraint(
            "label IN ('CALM', 'STRESSED')", name="ck_classifications_label"
        ),
        CheckConstraint(
            "stress_prob >= 0 AND stress_prob <= 1",
            name="ck_classifications_stress_prob",
        ),
        Index(
            "one_classification_per_window",
            "session_id",
            "window_start",
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    session_id: Mapped[int] = mapped_column(
        ForeignKey("shift_sessions.id"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    window_start: Mapped[datetime] = mapped_column(Timestamp, nullable=False)
    window_end: Mapped[datetime] = mapped_column(Timestamp, nullable=False)
    hr_mean: Mapped[float] = mapped_column(Float, nullable=False)
    rmssd: Mapped[float] = mapped_column(Float, nullable=False)
    sma: Mapped[float] = mapped_column(Float, nullable=False)
    temp_mean: Mapped[float] = mapped_column(Float, nullable=False)
    temp_delta: Mapped[float] = mapped_column(Float, nullable=False)
    label: Mapped[str] = mapped_column(String, nullable=False)
    stress_prob: Mapped[float] = mapped_column(Float, nullable=False)
    is_calibrating: Mapped[bool] = mapped_column(Boolean, nullable=False)
    model_version: Mapped[str | None] = mapped_column(String, nullable=True)
