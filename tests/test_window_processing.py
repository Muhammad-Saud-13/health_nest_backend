from datetime import UTC, date, datetime, time, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.organization import Department, Plant
from app.models.processing import ProcessingWindow
from app.models.sensor import SensorPacket
from app.models.shift import ShiftSession, ShiftType
from app.models.user import User
from app.schemas.ingestion import ValidatedSensorPacket
from app.services.window_processing import (
    SensorWindowSamples,
    assemble_sensor_window,
    candidate_window_starts,
    is_window_data_complete,
    record_ready_windows,
)

SESSION_START = datetime(2026, 11, 26, 4, tzinfo=UTC)


def _settings() -> Settings:
    return Settings(
        database_url="postgresql://user:password@localhost/healthnest",
        ppg_sample_rate_hz=100,
        window_seconds=60,
        window_step_seconds=30,
    )


def _packet(
    captured_at: datetime,
    samples: list[int],
) -> SensorPacket:
    return SensorPacket(
        session_id=1,
        user_id=1,
        captured_at=captured_at,
        ppg_raw=samples,
        accel_x=0.1,
        accel_y=0.2,
        accel_z=0.9,
        temperature=36.5,
        spo2=None,
        expires_at=captured_at + timedelta(hours=48),
    )


def test_window_assembly_sorts_and_deduplicates_overlapping_ppg_samples() -> None:
    packets = [
        _packet(SESSION_START + timedelta(milliseconds=20), [3, 4, 5]),
        _packet(SESSION_START, [1, 2, 3]),
    ]

    samples = assemble_sensor_window(
        packets,
        window_start=SESSION_START,
        window_end=SESSION_START + timedelta(seconds=60),
        sample_rate_hz=100,
    )

    assert samples.ppg_samples == (1, 2, 3, 4, 5)
    assert samples.accelerometer_sample_count == 2
    assert samples.temperature_sample_count == 2


def test_window_candidates_are_anchored_and_overlap_by_thirty_seconds() -> None:
    packet = ValidatedSensorPacket(
        timestamp=SESSION_START + timedelta(seconds=30),
        ppg_raw=[1] * 100,
        accel_x=0.1,
        accel_y=0.2,
        accel_z=0.9,
        temperature=36.5,
        spo2=None,
    )

    starts = candidate_window_starts(SESSION_START, [packet], _settings())

    assert starts == [
        SESSION_START,
        SESSION_START + timedelta(seconds=30),
    ]


def test_window_completeness_requires_ninety_percent_ppg_and_observations() -> None:
    complete = assemble_sensor_window(
        [_packet(SESSION_START, [1] * 5_400)],
        window_start=SESSION_START,
        window_end=SESSION_START + timedelta(seconds=60),
        sample_rate_hz=100,
    )
    incomplete = assemble_sensor_window(
        [_packet(SESSION_START, [1] * 5_399)],
        window_start=SESSION_START,
        window_end=SESSION_START + timedelta(seconds=60),
        sample_rate_hz=100,
    )

    assert is_window_data_complete(complete, _settings())
    assert not is_window_data_complete(incomplete, _settings())


def test_window_completeness_requires_accelerometer_and_temperature() -> None:
    samples = SensorWindowSamples(
        window_start=SESSION_START,
        window_end=SESSION_START + timedelta(seconds=60),
        ppg_samples=(1,) * 5_400,
        accelerometer_samples=(),
        temperature_samples=(36.5,),
    )

    assert not is_window_data_complete(samples, _settings())


async def _create_session(
    db_session: AsyncSession,
) -> ShiftSession:
    suffix = uuid4().hex
    plant = Plant(name=f"Plant {suffix}")
    department = Department(name=f"Department {suffix}")
    db_session.add_all((plant, department))
    await db_session.flush()

    shift_type = ShiftType(
        plant_id=plant.id,
        name=f"Shift {suffix}",
        start_time=time(8),
        end_time=time(16),
        crosses_midnight=False,
    )
    user = User(
        employee_code=f"EMP-{suffix}",
        name="Window Test Employee",
        email=f"{suffix}@example.com",
        password_hash="not-used",
        role="EMPLOYEE",
        department_id=department.id,
        plant_id=plant.id,
        designation=None,
        is_active=True,
    )
    db_session.add_all((shift_type, user))
    await db_session.flush()

    shift_session = ShiftSession(
        user_id=user.id,
        shift_type_id=shift_type.id,
        assignment_id=None,
        department_id=department.id,
        shift_date=date(2026, 11, 26),
        started_at=SESSION_START,
        status="ACTIVE",
        start_method="MANUAL",
        baseline_status="PENDING",
        baseline_window_count=0,
    )
    db_session.add(shift_session)
    await db_session.flush()
    return shift_session


def _validated_packet(
    captured_at: datetime,
    sample_count: int,
) -> ValidatedSensorPacket:
    return ValidatedSensorPacket(
        timestamp=captured_at,
        ppg_raw=[1] * sample_count,
        accel_x=0.1,
        accel_y=0.2,
        accel_z=0.9,
        temperature=36.5,
        spo2=None,
    )


async def _persist_packet(
    db_session: AsyncSession,
    shift_session: ShiftSession,
    packet: ValidatedSensorPacket,
) -> None:
    db_session.add(
        SensorPacket(
            session_id=shift_session.id,
            user_id=shift_session.user_id,
            captured_at=packet.timestamp,
            ppg_raw=packet.ppg_raw,
            accel_x=packet.accel_x,
            accel_y=packet.accel_y,
            accel_z=packet.accel_z,
            temperature=packet.temperature,
            spo2=packet.spo2,
            expires_at=packet.timestamp + timedelta(hours=48),
        )
    )
    await db_session.flush()


@pytest.mark.asyncio
async def test_window_state_advances_from_insufficient_to_ready(
    db_session: AsyncSession,
) -> None:
    shift_session = await _create_session(db_session)
    first_packet = _validated_packet(SESSION_START, 1_000)
    await _persist_packet(db_session, shift_session, first_packet)

    await record_ready_windows(
        db_session,
        shift_session,
        [first_packet],
        now=SESSION_START + timedelta(seconds=60),
        settings=_settings(),
        request_id="test-request",
    )
    record = await db_session.scalar(select(ProcessingWindow))
    assert record is not None
    assert record.status == "INSUFFICIENT_DATA"

    second_packet = _validated_packet(
        SESSION_START + timedelta(seconds=10), 4_400
    )
    await _persist_packet(db_session, shift_session, second_packet)
    prepared = await record_ready_windows(
        db_session,
        shift_session,
        [second_packet],
        now=SESSION_START + timedelta(seconds=60),
        settings=_settings(),
        request_id="test-request",
    )
    record_count = await db_session.scalar(
        select(func.count()).select_from(ProcessingWindow)
    )
    record = await db_session.scalar(select(ProcessingWindow))

    assert len(prepared) == 1
    assert record_count == 1
    assert record is not None
    assert record.status == "READY"
    assert record.ppg_sample_count == 5_400
    assert record.is_calibrating
