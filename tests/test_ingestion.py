from datetime import UTC, date, datetime, time, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.main import create_app
from app.models.organization import Department, Plant
from app.models.sensor import IngestionBatch, SensorPacket
from app.models.shift import ShiftAssignment, ShiftSession, ShiftType
from app.models.user import User
from app.schemas.ingestion import SensorBatchRequest
from app.services.ingestion import (
    ingest_bootstrap_batch,
    ingest_session_batch,
    validate_sensor_batch,
)
from tests.settings_helpers import build_test_settings

NOW = datetime(2026, 11, 26, 4, 1, tzinfo=UTC)
SENSOR_PACKET = {
    "timestamp": "2026-11-26T04:00:00Z",
    "ppg_raw": [10, 20, 30],
    "accel_x": 0.12,
    "accel_y": -0.04,
    "accel_z": 0.98,
    "temperature": 36.5,
    "spo2": 98.0,
    "local_heart_rate": 74.0,
}


def _settings() -> Settings:
    return build_test_settings(
        organization_timezone="Asia/Karachi",
        max_sensor_packets_per_batch=50,
        sensor_packet_retention_hours=48,
    )


def test_packet_validation_returns_mixed_success_and_rejections() -> None:
    payload = SensorBatchRequest(
        batch_id=uuid4(),
        packets=[
            SENSOR_PACKET,
            {
                **SENSOR_PACKET,
                "timestamp": (NOW + timedelta(minutes=6)).isoformat(),
            },
            {**SENSOR_PACKET, "ppg_raw": []},
            {
                **SENSOR_PACKET,
                "timestamp": (NOW - timedelta(hours=49)).isoformat(),
            },
        ],
    )

    accepted, rejected = validate_sensor_batch(
        payload, now=NOW, settings=_settings()
    )

    assert len(accepted) == 1
    assert [item.code for item in rejected] == [
        "PACKET_TIMESTAMP_FUTURE",
        "PACKET_PPG_INVALID",
        "PACKET_TIMESTAMP_TOO_OLD",
    ]


def test_batch_with_no_packets_returns_documented_client_error() -> None:
    payload = SensorBatchRequest(batch_id=uuid4(), packets=[])

    with pytest.raises(AppError) as error:
        validate_sensor_batch(payload, now=NOW, settings=_settings())

    assert error.value.code == "INVALID_SENSOR_BATCH"
    assert error.value.status_code == 400


def test_batch_over_packet_count_limit_returns_413() -> None:
    payload = SensorBatchRequest(
        batch_id=uuid4(),
        packets=[SENSOR_PACKET] * 51,
    )

    with pytest.raises(AppError) as error:
        validate_sensor_batch(payload, now=NOW, settings=_settings())

    assert error.value.code == "INGEST_BATCH_TOO_LARGE"
    assert error.value.status_code == 413


def test_sensor_routes_publish_frontend_openapi_contract() -> None:
    schema = create_app().openapi()
    bootstrap = schema["paths"]["/api/v1/me/sensor-data"]["post"]
    session_upload = schema["paths"][
        "/api/v1/me/shift-sessions/{session_id}/sensor-data"
    ]["post"]
    schemas = schema["components"]["schemas"]

    assert bootstrap["summary"] == "Bootstrap sensor ingestion"
    assert bootstrap["security"]
    assert bootstrap["requestBody"]["content"]["application/json"]["schema"][
        "$ref"
    ].endswith("/SensorBatchRequest")
    assert "400" in bootstrap["responses"]
    assert "409" in bootstrap["responses"]
    assert "examples" in schemas["BootstrapSensorBatchResponse"]
    assert "local_heart_rate" in schemas["SensorBatchRequest"]["properties"][
        "packets"
    ]["items"]["properties"]
    ppg_description = schemas["SensorBatchRequest"]["properties"]["packets"][
        "items"
    ]["properties"]["ppg_raw"]["description"]
    assert "100 Hz" in ppg_description
    assert "100 samples" in ppg_description
    assert "6000" in ppg_description
    assert "5400" in ppg_description
    assert "two POSTs" in bootstrap["description"]
    assert session_upload["parameters"][0]["name"] == "session_id"
    assert "500" in session_upload["responses"]


async def _employee_and_shift(
    session: AsyncSession,
    *,
    with_assignment: bool,
    active_session: bool,
) -> tuple[User, ShiftSession | None, ShiftAssignment | None]:
    suffix = uuid4().hex
    plant = Plant(name=f"Plant {suffix}")
    department = Department(name=f"Department {suffix}")
    session.add_all((plant, department))
    await session.flush()

    shift_type = ShiftType(
        plant_id=plant.id,
        name=f"Shift {suffix}",
        start_time=time(8),
        end_time=time(16),
        crosses_midnight=False,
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

    assignment = None
    if with_assignment:
        assignment = ShiftAssignment(
            user_id=user.id,
            shift_type_id=shift_type.id,
            shift_date=date(2026, 11, 26),
        )
        session.add(assignment)
        await session.flush()

    shift_session = None
    if active_session:
        shift_session = ShiftSession(
            user_id=user.id,
            shift_type_id=shift_type.id,
            assignment_id=assignment.id if assignment is not None else None,
            department_id=department.id,
            shift_date=date(2026, 11, 26),
            started_at=NOW - timedelta(minutes=1),
            status="ACTIVE",
            start_method="MANUAL",
            baseline_status="PENDING",
            baseline_window_count=0,
        )
        session.add(shift_session)
        await session.flush()
    return user, shift_session, assignment


@pytest.mark.asyncio
async def test_batch_is_persisted_and_retry_returns_original_results(
    db_session: AsyncSession,
) -> None:
    user, shift_session, _ = await _employee_and_shift(
        db_session, with_assignment=False, active_session=True
    )
    assert shift_session is not None
    batch = SensorBatchRequest(
        batch_id=uuid4(),
        packets=[
            SENSOR_PACKET,
            {
                **SENSOR_PACKET,
                "timestamp": (NOW + timedelta(minutes=6)).isoformat(),
            },
        ],
    )

    first = await ingest_session_batch(
        db_session, user, shift_session, batch, now=NOW, settings=_settings()
    )
    retry = await ingest_session_batch(
        db_session, user, shift_session, batch, now=NOW, settings=_settings()
    )

    assert first.accepted == 1
    assert first.duplicates == 0
    assert first.rejected[0].code == "PACKET_TIMESTAMP_FUTURE"
    assert retry.accepted == 0
    assert retry.duplicates == 1
    assert retry.rejected == first.rejected
    assert await db_session.scalar(select(func.count()).select_from(SensorPacket)) == 1
    assert (
        await db_session.scalar(select(func.count()).select_from(IngestionBatch))
        == 1
    )


@pytest.mark.asyncio
async def test_bootstrap_starts_auto_session_from_matching_roster_packet(
    db_session: AsyncSession,
) -> None:
    user, _, assignment = await _employee_and_shift(
        db_session, with_assignment=True, active_session=False
    )
    assert assignment is not None
    batch = SensorBatchRequest(batch_id=uuid4(), packets=[SENSOR_PACKET])

    result = await ingest_bootstrap_batch(
        db_session, user, batch, now=NOW, settings=_settings()
    )
    created_session = await db_session.get(ShiftSession, result.session_id)

    assert result.session_id is not None
    assert result.accepted == 1
    assert created_session is not None
    assert created_session.start_method == "AUTO"
    assert created_session.assignment_id == assignment.id
    assert created_session.started_at == datetime(2026, 11, 26, 4, tzinfo=UTC)


@pytest.mark.asyncio
async def test_bootstrap_without_roster_does_not_store_batch(
    db_session: AsyncSession,
) -> None:
    user, _, _ = await _employee_and_shift(
        db_session, with_assignment=False, active_session=False
    )
    batch = SensorBatchRequest(batch_id=uuid4(), packets=[SENSOR_PACKET])

    with pytest.raises(AppError) as error:
        await ingest_bootstrap_batch(
            db_session, user, batch, now=NOW, settings=_settings()
        )

    assert error.value.code == "SESSION_REQUIRED"
    batch_count = await db_session.scalar(
        select(func.count()).select_from(IngestionBatch)
    )
    session_count = await db_session.scalar(
        select(func.count()).select_from(ShiftSession)
    )
    assert batch_count == 0
    assert session_count == 0


@pytest.mark.asyncio
async def test_all_invalid_bootstrap_returns_null_session_without_storage(
    db_session: AsyncSession,
) -> None:
    user, _, _ = await _employee_and_shift(
        db_session, with_assignment=False, active_session=False
    )
    batch = SensorBatchRequest(
        batch_id=uuid4(),
        packets=[{**SENSOR_PACKET, "ppg_raw": []}],
    )

    result = await ingest_bootstrap_batch(
        db_session, user, batch, now=NOW, settings=_settings()
    )

    assert result.session_id is None
    assert result.accepted == 0
    assert result.rejected[0].code == "PACKET_PPG_INVALID"
    batch_count = await db_session.scalar(
        select(func.count()).select_from(IngestionBatch)
    )
    packet_count = await db_session.scalar(
        select(func.count()).select_from(SensorPacket)
    )
    assert batch_count == 0
    assert packet_count == 0
