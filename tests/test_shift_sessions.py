from datetime import UTC, date, datetime, time, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.models.organization import Department, Plant
from app.models.shift import ShiftAssignment, ShiftSession, ShiftType
from app.models.user import User
from app.services.shift_sessions import (
    end_shift_session,
    ensure_session_accepts_write,
    get_active_shift_session,
    get_or_start_auto_shift_session,
    list_user_shift_types,
    manual_session_end,
    shift_interval,
    start_manual_shift_session,
)


def test_overnight_shift_interval_uses_local_shift_date() -> None:
    shift_type = ShiftType(
        start_time=time(20),
        end_time=time(4),
        crosses_midnight=True,
    )

    start_at, end_at = shift_interval(
        date(2026, 11, 26), shift_type, ZoneInfo("Asia/Karachi")
    )

    assert start_at == datetime(2026, 11, 26, 15, tzinfo=UTC)
    assert end_at == datetime(2026, 11, 26, 23, tzinfo=UTC)


def test_manual_session_deadline_uses_configured_hours() -> None:
    started_at = datetime(2026, 11, 26, 4, tzinfo=UTC)

    assert manual_session_end(started_at, 8) == datetime(
        2026, 11, 26, 12, tzinfo=UTC
    )


def test_shift_session_routes_are_registered() -> None:
    from app.main import create_app

    routes = create_app().openapi()["paths"]

    assert "/api/v1/me/shift-sessions/active" in routes
    assert "/api/v1/me/shift-sessions" in routes
    assert "/api/v1/me/shift-sessions/{session_id}/end" in routes
    assert "/api/v1/me/shift-types" in routes


async def _employee_with_shift(
    session: AsyncSession,
    *,
    assignment: bool,
    overnight: bool = False,
) -> tuple[User, ShiftAssignment | None, ShiftType]:
    suffix = uuid4().hex
    plant = Plant(name=f"Plant {suffix}")
    department = Department(name=f"Department {suffix}")
    session.add_all((plant, department))
    await session.flush()

    shift_type = ShiftType(
        plant_id=plant.id,
        name=f"Shift {suffix}",
        start_time=time(20) if overnight else time(8),
        end_time=time(4) if overnight else time(16),
        crosses_midnight=overnight,
    )
    user = User(
        employee_code=f"EMP-{suffix}",
        name="Test Employee",
        email=f"{suffix}@example.com",
        password_hash="not-used",
        role="EMPLOYEE",
        department_id=department.id,
        plant_id=plant.id,
        designation=None,
        is_active=True,
    )
    session.add_all((shift_type, user))
    await session.flush()

    shift_assignment = None
    if assignment:
        shift_assignment = ShiftAssignment(
            user_id=user.id,
            shift_type_id=shift_type.id,
            shift_date=date(2026, 11, 26),
        )
        session.add(shift_assignment)
        await session.flush()
    return user, shift_assignment, shift_type


def _settings() -> Settings:
    return Settings(
        database_url="postgresql://user:password@localhost/healthnest",
        organization_timezone="Asia/Karachi",
        manual_session_duration_hours=8,
    )


@pytest.mark.asyncio
async def test_first_packet_creates_auto_session_for_matching_assignment(
    db_session: AsyncSession,
) -> None:
    user, assignment, shift_type = await _employee_with_shift(
        db_session, assignment=True
    )
    captured_at = datetime(2026, 11, 26, 4, tzinfo=UTC)

    shift_session = await get_or_start_auto_shift_session(
        db_session,
        user,
        captured_at,
        now=datetime(2026, 11, 26, 4, 1, tzinfo=UTC),
        settings=_settings(),
    )

    assert assignment is not None
    assert shift_session.start_method == "AUTO"
    assert shift_session.assignment_id == assignment.id
    assert shift_session.shift_type_id == shift_type.id
    assert shift_session.started_at == captured_at


@pytest.mark.asyncio
async def test_first_packet_without_roster_requires_manual_session(
    db_session: AsyncSession,
) -> None:
    user, _, _ = await _employee_with_shift(db_session, assignment=False)

    with pytest.raises(AppError) as error:
        await get_or_start_auto_shift_session(
            db_session,
            user,
            datetime(2026, 11, 26, 4, tzinfo=UTC),
            now=datetime(2026, 11, 26, 4, 1, tzinfo=UTC),
            settings=_settings(),
        )

    assert error.value.code == "SESSION_REQUIRED"


@pytest.mark.asyncio
async def test_first_packet_reuses_the_existing_active_session(
    db_session: AsyncSession,
) -> None:
    user, _, shift_type = await _employee_with_shift(
        db_session, assignment=False
    )
    started_at = datetime(2026, 11, 26, 4, tzinfo=UTC)
    active_session = await start_manual_shift_session(
        db_session,
        user,
        shift_type_id=shift_type.id,
        now=started_at,
        settings=_settings(),
    )

    resolved = await get_or_start_auto_shift_session(
        db_session,
        user,
        started_at + timedelta(minutes=1),
        now=started_at + timedelta(minutes=1),
        settings=_settings(),
    )

    assert resolved.id == active_session.id
    assert resolved.start_method == "MANUAL"


@pytest.mark.asyncio
async def test_first_packet_does_not_reuse_a_closed_assignment_session(
    db_session: AsyncSession,
) -> None:
    user, assignment, shift_type = await _employee_with_shift(
        db_session, assignment=True
    )
    assert assignment is not None
    db_session.add(
        ShiftSession(
            user_id=user.id,
            shift_type_id=shift_type.id,
            assignment_id=assignment.id,
            department_id=user.department_id,
            shift_date=assignment.shift_date,
            started_at=datetime(2026, 11, 26, 4, tzinfo=UTC),
            ended_at=datetime(2026, 11, 26, 11, tzinfo=UTC),
            status="AUTO_CLOSED",
            start_method="AUTO",
            baseline_status="PENDING",
            baseline_window_count=0,
        )
    )
    await db_session.flush()

    with pytest.raises(AppError) as error:
        await get_or_start_auto_shift_session(
            db_session,
            user,
            datetime(2026, 11, 26, 4, tzinfo=UTC),
            now=datetime(2026, 11, 26, 4, 1, tzinfo=UTC),
            settings=_settings(),
        )

    assert error.value.code == "SESSION_REQUIRED"


@pytest.mark.asyncio
async def test_manual_unassigned_session_ends_at_server_time_and_is_idempotent(
    db_session: AsyncSession,
) -> None:
    user, _, shift_type = await _employee_with_shift(
        db_session, assignment=False
    )
    started_at = datetime(2026, 11, 26, 4, tzinfo=UTC)
    shift_session = await start_manual_shift_session(
        db_session,
        user,
        shift_type_id=shift_type.id,
        now=started_at,
        settings=_settings(),
    )

    ended_at = datetime(2026, 11, 26, 5, tzinfo=UTC)
    first_end = await end_shift_session(
        db_session,
        user,
        shift_session.id,
        now=ended_at,
        settings=_settings(),
    )
    repeated_end = await end_shift_session(
        db_session,
        user,
        shift_session.id,
        now=datetime(2026, 11, 26, 6, tzinfo=UTC),
        settings=_settings(),
    )

    assert first_end.status == "CLOSED"
    assert first_end.assignment_id is None
    assert first_end.ended_at == ended_at
    assert repeated_end.ended_at == ended_at


@pytest.mark.asyncio
async def test_manual_unassigned_session_lazily_auto_closes_after_configured_hours(
    db_session: AsyncSession,
) -> None:
    user, _, shift_type = await _employee_with_shift(
        db_session, assignment=False
    )
    started_at = datetime(2026, 11, 26, 4, tzinfo=UTC)
    shift_session = await start_manual_shift_session(
        db_session,
        user,
        shift_type_id=shift_type.id,
        now=started_at,
        settings=_settings(),
    )

    active = await get_active_shift_session(
        db_session,
        user,
        now=started_at + timedelta(hours=8, minutes=1),
        settings=_settings(),
    )

    assert active is None
    assert shift_session.status == "AUTO_CLOSED"
    assert shift_session.ended_at == started_at + timedelta(hours=8)


@pytest.mark.asyncio
async def test_zero_matching_assignment_requires_shift_type_selection(
    db_session: AsyncSession,
) -> None:
    user, _, shift_type = await _employee_with_shift(
        db_session, assignment=False
    )

    with pytest.raises(AppError) as error:
        await start_manual_shift_session(
            db_session,
            user,
            shift_type_id=None,
            now=datetime(2026, 11, 26, 4, tzinfo=UTC),
            settings=_settings(),
        )

    assert error.value.code == "SHIFT_TYPE_SELECTION_REQUIRED"

    shift_session = await start_manual_shift_session(
        db_session,
        user,
        shift_type_id=shift_type.id,
        now=datetime(2026, 11, 26, 4, tzinfo=UTC),
        settings=_settings(),
    )
    assert shift_session.assignment_id is None
    assert shift_session.shift_type_id == shift_type.id


@pytest.mark.asyncio
async def test_overlapping_assignments_require_selection_and_link_selected_assignment(
    db_session: AsyncSession,
) -> None:
    user, first_assignment, first_type = await _employee_with_shift(
        db_session, assignment=True
    )
    assert first_assignment is not None
    second_type = ShiftType(
        plant_id=first_type.plant_id,
        name=f"Overlapping {uuid4().hex}",
        start_time=first_type.start_time,
        end_time=first_type.end_time,
        crosses_midnight=first_type.crosses_midnight,
    )
    db_session.add(second_type)
    await db_session.flush()
    second_assignment = ShiftAssignment(
        user_id=user.id,
        shift_type_id=second_type.id,
        shift_date=first_assignment.shift_date,
    )
    db_session.add(second_assignment)
    await db_session.flush()

    with pytest.raises(AppError) as error:
        await start_manual_shift_session(
            db_session,
            user,
            shift_type_id=None,
            now=datetime(2026, 11, 26, 4, tzinfo=UTC),
            settings=_settings(),
        )
    assert error.value.code == "SHIFT_TYPE_SELECTION_REQUIRED"

    shift_session = await start_manual_shift_session(
        db_session,
        user,
        shift_type_id=second_type.id,
        now=datetime(2026, 11, 26, 4, tzinfo=UTC),
        settings=_settings(),
    )
    assert shift_session.assignment_id == second_assignment.id
    assert shift_session.shift_type_id == second_type.id


@pytest.mark.asyncio
async def test_employee_shift_type_list_is_scoped_to_plant_and_sorted(
    db_session: AsyncSession,
) -> None:
    user, _, first_type = await _employee_with_shift(
        db_session, assignment=False
    )
    second_type = ShiftType(
        plant_id=first_type.plant_id,
        name="A General",
        start_time=time(9),
        end_time=time(17),
        crosses_midnight=False,
    )
    other_plant = Plant(name=f"Other Plant {uuid4().hex}")
    db_session.add_all((second_type, other_plant))
    await db_session.flush()
    db_session.add(
        ShiftType(
            plant_id=other_plant.id,
            name="Other Shift",
            start_time=time(8),
            end_time=time(16),
            crosses_midnight=False,
        )
    )
    await db_session.flush()

    results = await list_user_shift_types(db_session, user)

    assert [item.name for item in results] == sorted(
        [first_type.name, "A General"]
    )
    assert all(item.plant_id == user.plant_id for item in results)


@pytest.mark.asyncio
async def test_second_manual_start_requires_refetching_active_session(
    db_session: AsyncSession,
) -> None:
    user, _, shift_type = await _employee_with_shift(
        db_session, assignment=False
    )
    now = datetime(2026, 11, 26, 4, tzinfo=UTC)
    await start_manual_shift_session(
        db_session,
        user,
        shift_type_id=shift_type.id,
        now=now,
        settings=_settings(),
    )

    with pytest.raises(AppError) as error:
        await start_manual_shift_session(
            db_session,
            user,
            shift_type_id=shift_type.id,
            now=now + timedelta(minutes=1),
            settings=_settings(),
        )

    assert error.value.code == "SESSION_ALREADY_ACTIVE"


@pytest.mark.asyncio
async def test_assigned_session_lazily_closes_at_scheduled_end(
    db_session: AsyncSession,
) -> None:
    user, assignment, shift_type = await _employee_with_shift(
        db_session, assignment=True
    )
    assert assignment is not None
    shift_session = ShiftSession(
        user_id=user.id,
        shift_type_id=shift_type.id,
        assignment_id=assignment.id,
        department_id=user.department_id,
        shift_date=assignment.shift_date,
        started_at=datetime(2026, 11, 26, 4, tzinfo=UTC),
        status="ACTIVE",
        start_method="MANUAL",
        baseline_status="PENDING",
        baseline_window_count=0,
    )
    db_session.add(shift_session)
    await db_session.flush()

    active = await get_active_shift_session(
        db_session,
        user,
        now=datetime(2026, 11, 26, 11, tzinfo=UTC),
        settings=_settings(),
    )

    assert active is None
    assert shift_session.status == "AUTO_CLOSED"
    assert shift_session.ended_at == datetime(2026, 11, 26, 11, tzinfo=UTC)


@pytest.mark.asyncio
async def test_closed_session_write_grace_is_exactly_24_hours(
    db_session: AsyncSession,
) -> None:
    user, _, shift_type = await _employee_with_shift(
        db_session, assignment=False
    )
    started_at = datetime(2026, 11, 26, 4, tzinfo=UTC)
    shift_session = await start_manual_shift_session(
        db_session,
        user,
        shift_type_id=shift_type.id,
        now=started_at,
        settings=_settings(),
    )
    ended_at = started_at + timedelta(hours=1)
    await end_shift_session(
        db_session,
        user,
        shift_session.id,
        now=ended_at,
        settings=_settings(),
    )

    accepted = await ensure_session_accepts_write(
        db_session,
        user,
        shift_session.id,
        now=ended_at + timedelta(hours=24),
        settings=_settings(),
    )
    assert accepted.status == "CLOSED"

    with pytest.raises(AppError) as error:
        await ensure_session_accepts_write(
            db_session,
            user,
            shift_session.id,
            now=ended_at + timedelta(hours=24, seconds=1),
            settings=_settings(),
        )
    assert error.value.code == "SESSION_NOT_ACCEPTING_DATA"


@pytest.mark.asyncio
async def test_assignment_cannot_have_more_than_one_closed_session(
    db_session: AsyncSession,
) -> None:
    user, assignment, shift_type = await _employee_with_shift(
        db_session, assignment=True
    )
    assert assignment is not None
    db_session.add(
        ShiftSession(
            user_id=user.id,
            shift_type_id=shift_type.id,
            assignment_id=assignment.id,
            department_id=user.department_id,
            shift_date=assignment.shift_date,
            started_at=datetime(2026, 11, 26, 4, tzinfo=UTC),
            ended_at=datetime(2026, 11, 26, 11, tzinfo=UTC),
            status="CLOSED",
            start_method="MANUAL",
            baseline_status="PENDING",
            baseline_window_count=0,
        )
    )
    await db_session.flush()

    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(
                ShiftSession(
                    user_id=user.id,
                    shift_type_id=shift_type.id,
                    assignment_id=assignment.id,
                    department_id=user.department_id,
                    shift_date=assignment.shift_date,
                    started_at=datetime(2026, 11, 26, 4, tzinfo=UTC),
                    ended_at=datetime(2026, 11, 26, 11, tzinfo=UTC),
                    status="CLOSED",
                    start_method="MANUAL",
                    baseline_status="PENDING",
                    baseline_window_count=0,
                )
            )
            await db_session.flush()
