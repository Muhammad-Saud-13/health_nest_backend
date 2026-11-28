from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamp


class ProcessingWindow(Base):
    __tablename__ = "processing_windows"
    __table_args__ = (
        CheckConstraint(
            "window_end > window_start",
            name="ck_processing_windows_order",
        ),
        CheckConstraint(
            "status IN ('INSUFFICIENT_DATA', 'READY', 'FAILED', 'PROCESSED')",
            name="ck_processing_windows_status",
        ),
        CheckConstraint(
            "ppg_sample_count >= 0",
            name="ck_processing_windows_ppg_count",
        ),
        CheckConstraint(
            "accelerometer_sample_count >= 0",
            name="ck_processing_windows_accelerometer_count",
        ),
        CheckConstraint(
            "temperature_sample_count >= 0",
            name="ck_processing_windows_temperature_count",
        ),
        Index(
            "unique_processing_window",
            "session_id",
            "window_start",
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    session_id: Mapped[int] = mapped_column(
        ForeignKey("shift_sessions.id"), nullable=False
    )
    window_start: Mapped[datetime] = mapped_column(Timestamp, nullable=False)
    window_end: Mapped[datetime] = mapped_column(Timestamp, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    ppg_sample_count: Mapped[int] = mapped_column(Integer, nullable=False)
    accelerometer_sample_count: Mapped[int] = mapped_column(Integer, nullable=False)
    temperature_sample_count: Mapped[int] = mapped_column(Integer, nullable=False)
    is_calibrating: Mapped[bool] = mapped_column(Boolean, nullable=False)
    failure_code: Mapped[str | None] = mapped_column(String, nullable=True)
