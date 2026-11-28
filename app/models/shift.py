from datetime import date, datetime, time

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Time,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamp


class ShiftType(Base):
    __tablename__ = "shift_types"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    plant_id: Mapped[int] = mapped_column(ForeignKey("plants.id"), nullable=False)
    name: Mapped[str] = mapped_column(String, nullable=False)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    crosses_midnight: Mapped[bool] = mapped_column(Boolean, nullable=False)


class ShiftAssignment(Base):
    __tablename__ = "shift_assignments"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "shift_date",
            "shift_type_id",
            name="uq_shift_assignments_user_date_type",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    shift_type_id: Mapped[int] = mapped_column(
        ForeignKey("shift_types.id"), nullable=False
    )
    shift_date: Mapped[date] = mapped_column(Date, nullable=False)


class ShiftSession(Base):
    __tablename__ = "shift_sessions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('ACTIVE', 'CLOSED', 'AUTO_CLOSED')",
            name="ck_shift_sessions_status",
        ),
        CheckConstraint(
            "start_method IN ('MANUAL', 'AUTO')",
            name="ck_shift_sessions_start_method",
        ),
        CheckConstraint(
            "baseline_status IN ('PENDING', 'DONE', 'FALLBACK')",
            name="ck_shift_sessions_baseline_status",
        ),
        CheckConstraint(
            "baseline_window_count >= 0",
            name="ck_shift_sessions_baseline_window_count",
        ),
        Index(
            "one_active_session_per_user",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'ACTIVE'"),
        ),
        Index(
            "one_session_per_assignment",
            "assignment_id",
            unique=True,
            postgresql_where=text("assignment_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    shift_type_id: Mapped[int] = mapped_column(
        ForeignKey("shift_types.id"), nullable=False
    )
    assignment_id: Mapped[int | None] = mapped_column(
        ForeignKey("shift_assignments.id"), nullable=True
    )
    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.id"), nullable=False
    )
    shift_date: Mapped[date] = mapped_column(Date, nullable=False)
    started_at: Mapped[datetime] = mapped_column(Timestamp, nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(Timestamp, nullable=True)
    status: Mapped[str] = mapped_column(
        String, nullable=False, server_default=text("'ACTIVE'")
    )
    start_method: Mapped[str] = mapped_column(String, nullable=False)
    baseline_temp: Mapped[float | None] = mapped_column(Float, nullable=True)
    baseline_status: Mapped[str] = mapped_column(
        String, nullable=False, server_default=text("'PENDING'")
    )
    baseline_window_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
