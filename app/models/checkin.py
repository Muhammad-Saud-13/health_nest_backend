from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Identity,
    Index,
    SmallInteger,
    String,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamp


class Checkin(Base):
    __tablename__ = "checkins"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('SHIFT_START', 'ON_DEMAND')", name="ck_checkins_kind"
        ),
        CheckConstraint("feeling BETWEEN 1 AND 3", name="ck_checkins_feeling"),
        CheckConstraint("pain BETWEEN 1 AND 3", name="ck_checkins_pain"),
        CheckConstraint("stress_self BETWEEN 1 AND 3", name="ck_checkins_stress_self"),
        Index(
            "one_shift_start_checkin_per_session",
            "session_id",
            unique=True,
            postgresql_where=text("kind = 'SHIFT_START'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    session_id: Mapped[int] = mapped_column(
        ForeignKey("shift_sessions.id"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    kind: Mapped[str] = mapped_column(String, nullable=False)
    feeling: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    pain: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    stress_self: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    submitted_at: Mapped[datetime] = mapped_column(Timestamp, nullable=False)
