from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.models.shift import ShiftAssignment, ShiftSession, ShiftType
from app.models.user import User


def shift_interval(
    shift_date: date,
    shift_type: ShiftType,
    timezone: ZoneInfo,
) -> tuple[datetime, datetime]:
    start_local = datetime.combine(
        shift_date, shift_type.start_time, tzinfo=timezone
    )
    end_date = shift_date + timedelta(days=int(shift_type.crosses_midnight))
    end_local = datetime.combine(end_date, shift_type.end_time, tzinfo=timezone)
    return start_local.astimezone(UTC), end_local.astimezone(UTC)


def manual_session_end(
    started_at: datetime, duration_hours: int
) -> datetime:
    return started_at.astimezone(UTC) + timedelta(hours=duration_hours)


async def _lock_user(session: AsyncSession, user_id: int) -> None:
    await session.execute(
        select(User.id).where(User.id == user_id).with_for_update()
    )


async def _covering_assignments(
    session: AsyncSession,
    user_id: int,
    plant_id: int | None,
    at: datetime,
    settings: Settings,
) -> list[tuple[ShiftAssignment, ShiftType]]:
    if plant_id is None:
        return []
    timezone = ZoneInfo(settings.organization_timezone)
    local_date = at.astimezone(timezone).date()
    result = await session.execute(
        select(ShiftAssignment, ShiftType)
        .join(ShiftType, ShiftType.id == ShiftAssignment.shift_type_id)
        .where(
            ShiftAssignment.user_id == user_id,
            ShiftType.plant_id == plant_id,
            ShiftAssignment.shift_date.in_(
                (local_date, local_date - timedelta(days=1))
            ),
        )
    )
    matches: list[tuple[ShiftAssignment, ShiftType]] = []
    packet_time = at.astimezone(UTC)
    for assignment, shift_type in result.all():
        start_at, end_at = shift_interval(
            assignment.shift_date, shift_type, timezone
        )
        if start_at <= packet_time < end_at:
            matches.append((assignment, shift_type))
    return matches


async def _assignment_end(
    session: AsyncSession,
    assignment_id: int,
    settings: Settings,
) -> datetime:
    result = await session.execute(
        select(ShiftAssignment.shift_date, ShiftType)
        .join(ShiftType, ShiftType.id == ShiftAssignment.shift_type_id)
        .where(ShiftAssignment.id == assignment_id)
    )
    record = result.one_or_none()
    if record is None:
        raise AppError(
            code="INTERNAL_DATABASE_ERROR",
            status_code=500,
            message="Shift-session schedule could not be loaded.",
        )
    shift_date, shift_type = record
    _, end_at = shift_interval(
        shift_date,
        shift_type,
        ZoneInfo(settings.organization_timezone),
    )
    return end_at


async def session_end_at(
    session: AsyncSession,
    shift_session: ShiftSession,
    settings: Settings | None = None,
) -> datetime:
    configuration = settings or get_settings()
    if shift_session.assignment_id is not None:
        return await _assignment_end(
            session, shift_session.assignment_id, configuration
        )
    return manual_session_end(
        shift_session.started_at,
        configuration.manual_session_duration_hours,
    )


async def _auto_close_if_due(
    session: AsyncSession,
    shift_session: ShiftSession,
    now: datetime,
    settings: Settings,
) -> bool:
    if shift_session.status != "ACTIVE":
        return False
    deadline = await session_end_at(session, shift_session, settings)
    if deadline > now.astimezone(UTC):
        return False
    shift_session.status = "AUTO_CLOSED"
    shift_session.ended_at = deadline
    await session.flush()
    return True


async def _active_session(
    session: AsyncSession,
    user_id: int,
    now: datetime,
    settings: Settings,
) -> ShiftSession | None:
    result = await session.execute(
        select(ShiftSession)
        .where(
            ShiftSession.user_id == user_id,
            ShiftSession.status == "ACTIVE",
        )
        .with_for_update()
    )
    shift_session = result.scalar_one_or_none()
    if shift_session is None:
        return None
    if await _auto_close_if_due(session, shift_session, now, settings):
        await session.commit()
        await _lock_user(session, user_id)
        return await _active_session(session, user_id, now, settings)
    return shift_session


def _session_required(message: str) -> AppError:
    return AppError(
        code="SESSION_REQUIRED",
        status_code=409,
        message=message,
    )


def _shift_type_selection_required() -> AppError:
    return AppError(
        code="SHIFT_TYPE_SELECTION_REQUIRED",
        status_code=409,
        message="Select a shift type to start your session.",
    )


async def list_user_shift_types(
    session: AsyncSession,
    user: User,
) -> list[ShiftType]:
    if user.plant_id is None:
        return []
    result = await session.scalars(
        select(ShiftType)
        .where(ShiftType.plant_id == user.plant_id)
        .order_by(ShiftType.name, ShiftType.id)
    )
    return list(result.all())


async def get_active_shift_session(
    session: AsyncSession,
    user: User,
    *,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> ShiftSession | None:
    configuration = settings or get_settings()
    request_time = now or datetime.now(UTC)
    await _lock_user(session, user.id)
    return await _active_session(
        session, user.id, request_time, configuration
    )


async def start_manual_shift_session(
    session: AsyncSession,
    user: User,
    *,
    shift_type_id: int | None,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> ShiftSession:
    configuration = settings or get_settings()
    request_time = (now or datetime.now(UTC)).astimezone(UTC)
    await _lock_user(session, user.id)
    if await _active_session(session, user.id, request_time, configuration):
        raise AppError(
            code="SESSION_ALREADY_ACTIVE",
            status_code=409,
            message="An active shift session already exists.",
        )
    if user.department_id is None:
        raise _invalid_employee_field(
            "department_id is required to start a shift session."
        )

    matches = await _covering_assignments(
        session, user.id, user.plant_id, request_time, configuration
    )
    assignment: ShiftAssignment | None = None
    shift_type: ShiftType | None = None
    unused_matches = []
    for candidate, candidate_type in matches:
        existing_session_id = await session.scalar(
            select(ShiftSession.id).where(
                ShiftSession.assignment_id == candidate.id
            )
        )
        if existing_session_id is None:
            unused_matches.append((candidate, candidate_type))

    if not unused_matches and shift_type_id is None:
        raise _shift_type_selection_required()
    if len(unused_matches) > 1 and shift_type_id is None:
        raise _shift_type_selection_required()

    if len(unused_matches) == 1:
        candidate, candidate_type = unused_matches[0]
        if shift_type_id is not None and shift_type_id != candidate_type.id:
            raise _invalid_shift_type(
                "shift_type_id must match the current roster assignment."
            )
        assignment = candidate
        shift_type = candidate_type
    elif shift_type_id is not None:
        shift_type = await session.scalar(
            select(ShiftType).where(
                ShiftType.id == shift_type_id,
                ShiftType.plant_id == user.plant_id,
            )
        )
        if shift_type is None:
            raise _invalid_shift_type(
                "shift_type_id must belong to the employee's plant."
            )
        if len(unused_matches) > 1:
            selected_matches = [
                (candidate, candidate_type)
                for candidate, candidate_type in unused_matches
                if candidate_type.id == shift_type.id
            ]
            if len(selected_matches) == 1:
                assignment = selected_matches[0][0]
            elif len(selected_matches) > 1:
                raise _shift_type_selection_required()

    shift_session = ShiftSession(
        user_id=user.id,
        shift_type_id=shift_type.id,
        assignment_id=None if assignment is None else assignment.id,
        department_id=user.department_id,
        shift_date=(
            request_time.astimezone(
                ZoneInfo(configuration.organization_timezone)
            ).date()
            if assignment is None
            else assignment.shift_date
        ),
        started_at=request_time,
        status="ACTIVE",
        start_method="MANUAL",
        baseline_status="PENDING",
        baseline_window_count=0,
    )
    session.add(shift_session)
    await session.flush()
    return shift_session


async def get_or_start_auto_shift_session(
    session: AsyncSession,
    user: User,
    captured_at: datetime,
    *,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> ShiftSession:
    configuration = settings or get_settings()
    request_time = (now or datetime.now(UTC)).astimezone(UTC)
    if captured_at.tzinfo is None or captured_at.utcoffset() is None:
        raise AppError(
            code="VALIDATION_ERROR",
            status_code=422,
            message="Sensor packet timestamp must include a timezone.",
        )
    packet_time = captured_at.astimezone(UTC)
    await _lock_user(session, user.id)
    active = await _active_session(
        session, user.id, request_time, configuration
    )
    if active is not None:
        return active
    if user.department_id is None:
        raise _invalid_employee_field(
            "department_id is required to start a shift session."
        )

    matches = await _covering_assignments(
        session, user.id, user.plant_id, packet_time, configuration
    )
    if len(matches) != 1:
        raise _session_required(
            "A unique roster assignment is required to start a session "
            "automatically."
        )
    assignment, shift_type = matches[0]
    existing_session_id = await session.scalar(
        select(ShiftSession.id).where(
            ShiftSession.assignment_id == assignment.id
        )
    )
    if existing_session_id is not None:
        raise _session_required(
            "This roster assignment already has a shift session."
        )

    shift_session = ShiftSession(
        user_id=user.id,
        shift_type_id=shift_type.id,
        assignment_id=assignment.id,
        department_id=user.department_id,
        shift_date=assignment.shift_date,
        started_at=packet_time,
        status="ACTIVE",
        start_method="AUTO",
        baseline_status="PENDING",
        baseline_window_count=0,
    )
    session.add(shift_session)
    await session.flush()
    await _auto_close_if_due(session, shift_session, request_time, configuration)
    return shift_session


async def end_shift_session(
    session: AsyncSession,
    user: User,
    session_id: int,
    *,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> ShiftSession:
    configuration = settings or get_settings()
    request_time = (now or datetime.now(UTC)).astimezone(UTC)
    await _lock_user(session, user.id)
    result = await session.execute(
        select(ShiftSession)
        .where(
            ShiftSession.id == session_id,
            ShiftSession.user_id == user.id,
        )
        .with_for_update()
    )
    shift_session = result.scalar_one_or_none()
    if shift_session is None:
        raise AppError(
            code="SESSION_NOT_FOUND",
            status_code=404,
            message="Shift session was not found.",
        )

    await _auto_close_if_due(
        session, shift_session, request_time, configuration
    )
    if shift_session.status == "ACTIVE":
        shift_session.status = "CLOSED"
        shift_session.ended_at = request_time
        await session.flush()
    return shift_session


async def ensure_session_accepts_write(
    session: AsyncSession,
    user: User,
    session_id: int,
    *,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> ShiftSession:
    configuration = settings or get_settings()
    request_time = (now or datetime.now(UTC)).astimezone(UTC)
    await _lock_user(session, user.id)
    result = await session.execute(
        select(ShiftSession)
        .where(
            ShiftSession.id == session_id,
            ShiftSession.user_id == user.id,
        )
        .with_for_update()
    )
    shift_session = result.scalar_one_or_none()
    if shift_session is None:
        raise AppError(
            code="SESSION_NOT_FOUND",
            status_code=404,
            message="Shift session was not found.",
        )

    auto_closed = await _auto_close_if_due(
        session, shift_session, request_time, configuration
    )
    if shift_session.status != "ACTIVE":
        if shift_session.ended_at is None:
            raise AppError(
                code="INTERNAL_DATABASE_ERROR",
                status_code=500,
                message="Shift-session end time is unavailable.",
            )
        if request_time > shift_session.ended_at + timedelta(hours=24):
            if auto_closed:
                await session.commit()
            raise AppError(
                code="SESSION_NOT_ACCEPTING_DATA",
                status_code=409,
                message="This shift session no longer accepts data.",
            )
    return shift_session


def _invalid_shift_type(message: str) -> AppError:
    return AppError(
        code="VALIDATION_ERROR",
        status_code=422,
        message=message,
        details=[
            {
                "field": "shift_type_id",
                "message": message,
                "type": "value_error",
            }
        ],
    )


def _invalid_employee_field(message: str) -> AppError:
    return AppError(
        code="VALIDATION_ERROR",
        status_code=422,
        message=message,
        details=[
            {
                "field": "department_id",
                "message": message,
                "type": "value_error",
            }
        ],
    )
