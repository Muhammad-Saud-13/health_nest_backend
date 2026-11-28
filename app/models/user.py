from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamp


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('HR', 'EMPLOYEE')", name="ck_users_role"),
        Index("unique_user_email", "email", unique=True),
        Index("unique_employee_code", "employee_code", unique=True),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    employee_code: Mapped[str] = mapped_column(String, nullable=False)
    name: Mapped[str] = mapped_column(String, nullable=False)
    email: Mapped[str] = mapped_column(String, nullable=False)
    password_hash: Mapped[str] = mapped_column(String, nullable=False)
    role: Mapped[str] = mapped_column(String, nullable=False)
    department_id: Mapped[int | None] = mapped_column(
        ForeignKey("departments.id"), nullable=True
    )
    plant_id: Mapped[int | None] = mapped_column(ForeignKey("plants.id"), nullable=True)
    designation: Mapped[str | None] = mapped_column(String, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    token_version: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    last_activity_at: Mapped[datetime | None] = mapped_column(Timestamp, nullable=True)


class Device(Base):
    __tablename__ = "devices"
    __table_args__ = (Index("unique_device_uuid", "device_uuid", unique=True),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    device_uuid: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    label: Mapped[str | None] = mapped_column(String, nullable=True)
    assigned_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
