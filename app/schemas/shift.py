from datetime import date, datetime, time
from typing import Literal

from pydantic import Field

from app.schemas.common import SchemaBase


class ShiftSessionStartRequest(SchemaBase):
    start_method: Literal["MANUAL"] = "MANUAL"
    shift_type_id: int | None = Field(default=None, gt=0)


class ShiftSessionResponse(SchemaBase):
    id: int
    user_id: int
    shift_type_id: int
    assignment_id: int | None
    department_id: int
    shift_date: date
    started_at: datetime
    ended_at: datetime | None
    status: Literal["ACTIVE", "CLOSED", "AUTO_CLOSED"]
    start_method: Literal["MANUAL", "AUTO"]
    baseline_temp: float | None
    baseline_status: Literal["PENDING", "DONE", "FALLBACK"]
    baseline_window_count: int


class ShiftTypeResponse(SchemaBase):
    id: int
    name: str
    start_time: time
    end_time: time
    crosses_midnight: bool
