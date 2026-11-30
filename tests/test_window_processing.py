from datetime import UTC, date, datetime, time, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.ml.features import (
    FeatureExtractionConfig,
    FeatureVector,
    SignalQualityError,
)
from app.models.alert import Alert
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
from tests.settings_helpers import build_test_settings

SESSION_START = datetime(2026, 11, 26, 4, tzinfo=UTC)


def _settings() -> Settings:
    return build_test_settings(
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
    temperature: float = 36.5,
) -> ValidatedSensorPacket:
    return ValidatedSensorPacket(
        timestamp=captured_at,
        ppg_raw=[1] * sample_count,
        accel_x=0.1,
        accel_y=0.2,
        accel_z=0.9,
        temperature=temperature,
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


@pytest.mark.asyncio
async def test_ready_window_uses_primary_baseline_and_returns_features(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shift_session = await _create_session(db_session)
    baseline_packet = _validated_packet(SESSION_START, 1)
    window_packet = _validated_packet(
        SESSION_START + timedelta(minutes=5), 6_000
    )
    await _persist_packet(db_session, shift_session, baseline_packet)
    await _persist_packet(db_session, shift_session, window_packet)
    expected_features = FeatureVector(72.0, 0.04, 1.2, 36.5, 0.3)
    monkeypatch.setattr(
        "app.services.window_processing.extract_features",
        lambda *args, **kwargs: expected_features,
    )

    prepared = await record_ready_windows(
        db_session,
        shift_session,
        [window_packet],
        now=SESSION_START + timedelta(minutes=6),
        settings=_settings(),
        request_id="test-request",
    )
    record = await db_session.scalar(
        select(ProcessingWindow).where(
            ProcessingWindow.window_start
            == SESSION_START + timedelta(minutes=5)
        )
    )

    assert shift_session.baseline_status == "DONE"
    assert shift_session.baseline_temp == pytest.approx(36.5)
    assert shift_session.baseline_window_count == 1
    assert len(prepared) == 1
    assert prepared[0].features == expected_features
    assert record is not None
    assert not record.is_calibrating
    assert record.status == "READY"


@pytest.mark.asyncio
async def test_empty_primary_window_uses_fallback_baseline(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shift_session = await _create_session(db_session)
    fallback_packet = _validated_packet(
        SESSION_START + timedelta(minutes=5), 1
    )
    window_packet = _validated_packet(
        SESSION_START + timedelta(minutes=10), 6_000
    )
    await _persist_packet(db_session, shift_session, fallback_packet)
    await _persist_packet(db_session, shift_session, window_packet)
    expected_features = FeatureVector(72.0, 0.04, 1.2, 36.8, 0.3)
    monkeypatch.setattr(
        "app.services.window_processing.extract_features",
        lambda *args, **kwargs: expected_features,
    )

    prepared = await record_ready_windows(
        db_session,
        shift_session,
        [window_packet],
        now=SESSION_START + timedelta(minutes=11),
        settings=_settings(),
        request_id="test-request",
    )

    assert shift_session.baseline_status == "FALLBACK"
    assert shift_session.baseline_temp == pytest.approx(36.5)
    assert shift_session.baseline_window_count == 1
    assert len(prepared) == 1
    assert prepared[0].features == expected_features


@pytest.mark.asyncio
async def test_pending_fallback_is_completed_by_delayed_packet(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shift_session = await _create_session(db_session)
    window_packet = _validated_packet(
        SESSION_START + timedelta(minutes=10), 6_000
    )
    await _persist_packet(db_session, shift_session, window_packet)
    expected_features = FeatureVector(72.0, 0.04, 1.2, 36.8, 0.3)
    monkeypatch.setattr(
        "app.services.window_processing.extract_features",
        lambda *args, **kwargs: expected_features,
    )

    pending = await record_ready_windows(
        db_session,
        shift_session,
        [window_packet],
        now=SESSION_START + timedelta(minutes=11),
        settings=_settings(),
        request_id="test-request",
    )
    record = await db_session.scalar(
        select(ProcessingWindow).where(
            ProcessingWindow.window_start
            == SESSION_START + timedelta(minutes=10)
        )
    )

    assert shift_session.baseline_status == "PENDING"
    assert len(pending) == 1
    assert pending[0].features is None
    assert record is not None
    assert record.is_calibrating
    assert record.status == "READY"

    delayed_fallback_packet = _validated_packet(
        SESSION_START + timedelta(minutes=5), 1
    )
    await _persist_packet(db_session, shift_session, delayed_fallback_packet)
    prepared = await record_ready_windows(
        db_session,
        shift_session,
        [delayed_fallback_packet],
        now=SESSION_START + timedelta(minutes=12),
        settings=_settings(),
        request_id="test-request",
    )

    assert shift_session.baseline_status == "FALLBACK"
    assert shift_session.baseline_temp == pytest.approx(36.5)
    assert len(prepared) == 1
    assert prepared[0].record.window_start == (
        SESSION_START + timedelta(minutes=10)
    )
    assert prepared[0].features == expected_features
    assert not prepared[0].record.is_calibrating


@pytest.mark.asyncio
async def test_late_primary_reading_replaces_fallback_baseline(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shift_session = await _create_session(db_session)
    fallback_packet = _validated_packet(
        SESSION_START + timedelta(minutes=5), 1
    )
    window_packet = _validated_packet(
        SESSION_START + timedelta(minutes=10), 6_000
    )
    await _persist_packet(db_session, shift_session, fallback_packet)
    await _persist_packet(db_session, shift_session, window_packet)

    def features_with_baseline(
        ppg_samples: tuple[int, ...],
        sample_rate_hz: int,
        accelerometer_samples: tuple[tuple[float, float, float], ...],
        temperature_samples: tuple[float, ...],
        baseline_temperature: float | None,
        config: FeatureExtractionConfig,
    ) -> FeatureVector:
        assert baseline_temperature is not None
        return FeatureVector(72.0, 0.04, 1.2, 36.8, 36.8 - baseline_temperature)

    monkeypatch.setattr(
        "app.services.window_processing.extract_features",
        features_with_baseline,
    )
    await record_ready_windows(
        db_session,
        shift_session,
        [window_packet],
        now=SESSION_START + timedelta(minutes=11),
        settings=_settings(),
        request_id="test-request",
    )
    late_primary_packet = _validated_packet(
        SESSION_START, 1, temperature=36.0
    )
    await _persist_packet(db_session, shift_session, late_primary_packet)

    refreshed = await record_ready_windows(
        db_session,
        shift_session,
        [late_primary_packet],
        now=SESSION_START + timedelta(minutes=12),
        settings=_settings(),
        request_id="test-request",
    )

    assert shift_session.baseline_status == "DONE"
    assert shift_session.baseline_temp == pytest.approx(36.0)
    assert len(refreshed) == 1
    assert refreshed[0].features is not None
    assert refreshed[0].features.temp_delta == pytest.approx(0.8)


@pytest.mark.asyncio
async def test_signal_quality_failure_is_persisted_without_failing_ingestion(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shift_session = await _create_session(db_session)
    baseline_packet = _validated_packet(SESSION_START, 1)
    window_packet = _validated_packet(
        SESSION_START + timedelta(minutes=5), 6_000
    )
    await _persist_packet(db_session, shift_session, baseline_packet)
    await _persist_packet(db_session, shift_session, window_packet)

    def fail_feature_extraction(*args: object, **kwargs: object) -> FeatureVector:
        raise SignalQualityError("test signal is unusable")

    monkeypatch.setattr(
        "app.services.window_processing.extract_features",
        fail_feature_extraction,
    )
    prepared = await record_ready_windows(
        db_session,
        shift_session,
        [window_packet],
        now=SESSION_START + timedelta(minutes=6),
        settings=_settings(),
        request_id="test-request",
    )
    record = await db_session.scalar(
        select(ProcessingWindow).where(
            ProcessingWindow.window_start
            == SESSION_START + timedelta(minutes=5)
        )
    )

    assert len(prepared) == 1
    assert prepared[0].features is None
    assert record is not None
    assert record.status == "FAILED"
    assert record.failure_code == "FEATURE_SIGNAL_QUALITY"


@pytest.mark.asyncio
async def test_closed_session_window_processing_does_not_create_alert(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shift_session = await _create_session(db_session)
    shift_session.status = "CLOSED"
    shift_session.ended_at = SESSION_START + timedelta(minutes=5)
    baseline_packet = _validated_packet(SESSION_START, 1)
    late_packet = _validated_packet(
        SESSION_START + timedelta(minutes=5), 6_000
    )
    await _persist_packet(db_session, shift_session, baseline_packet)
    await _persist_packet(db_session, shift_session, late_packet)
    monkeypatch.setattr(
        "app.services.window_processing.extract_features",
        lambda *args, **kwargs: FeatureVector(72.0, 0.04, 1.2, 36.5, 0.0),
    )

    await record_ready_windows(
        db_session,
        shift_session,
        [late_packet],
        now=SESSION_START + timedelta(minutes=6),
        settings=_settings(),
        request_id="test-request",
    )

    alert_count = await db_session.scalar(
        select(func.count()).select_from(Alert)
    )
    assert alert_count == 0
