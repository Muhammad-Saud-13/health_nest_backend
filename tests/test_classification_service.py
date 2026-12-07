import json
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from uuid import uuid4

import joblib
import numpy as np
import pytest
from sklearn.ensemble import RandomForestClassifier
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.ml.classifier import ArtifactClassifier, StubClassifier
from app.ml.features import FeatureExtractionConfig, FeatureVector
from app.models.classification import Classification
from app.models.organization import Department, Plant
from app.models.processing import ProcessingWindow
from app.models.shift import ShiftSession, ShiftType
from app.models.user import User
from app.schemas.ingestion import SensorBatchRequest
from app.services.classification import classify_prepared_windows
from app.services.classification_reads import get_latest_classification
from app.services.ingestion import ingest_session_batch
from app.services.window_processing import (
    PreparedSensorWindow,
    SensorWindowSamples,
)
from tests.settings_helpers import build_test_settings

SESSION_START = datetime(2026, 12, 7, 4, tzinfo=UTC)


def _settings(**overrides: object) -> Settings:
    return build_test_settings(
        ppg_sample_rate_hz=100,
        window_seconds=60,
        window_step_seconds=30,
        **overrides,
    )


async def _create_session(db_session: AsyncSession) -> ShiftSession:
    suffix = uuid4().hex[:8]
    department = Department(name=f"Assembly-{suffix}")
    plant = Plant(name=f"Plant-{suffix}")
    db_session.add_all([department, plant])
    await db_session.flush()

    shift_type = ShiftType(
        plant_id=plant.id,
        name="Morning",
        start_time=time(4, 0),
        end_time=time(12, 0),
        crosses_midnight=False,
    )
    user = User(
        employee_code=f"EMP-{suffix}",
        name="Worker",
        email=f"worker-{suffix}@example.com",
        password_hash="hashed",
        role="EMPLOYEE",
        department_id=department.id,
        plant_id=plant.id,
        is_active=True,
    )
    db_session.add_all([shift_type, user])
    await db_session.flush()

    shift_session = ShiftSession(
        user_id=user.id,
        shift_type_id=shift_type.id,
        department_id=department.id,
        shift_date=date(2026, 12, 7),
        started_at=SESSION_START,
        status="ACTIVE",
        start_method="MANUAL",
    )
    db_session.add(shift_session)
    await db_session.flush()
    return shift_session


def _build_prepared_window(
    shift_session: ShiftSession,
    *,
    window_start: datetime,
    features: FeatureVector,
    baseline_refreshed: bool = False,
) -> PreparedSensorWindow:
    window_end = window_start + timedelta(seconds=60)
    record = ProcessingWindow(
        session_id=shift_session.id,
        window_start=window_start,
        window_end=window_end,
        status="READY",
        ppg_sample_count=6_000,
        accelerometer_sample_count=1,
        temperature_sample_count=1,
        is_calibrating=False,
    )
    samples = SensorWindowSamples(
        window_start=window_start,
        window_end=window_end,
        ppg_samples=(),
        accelerometer_samples=(),
        temperature_samples=(),
    )
    return PreparedSensorWindow(
        record=record,
        samples=samples,
        features=features,
        baseline_refreshed=baseline_refreshed,
    )


@pytest.mark.asyncio
async def test_classify_prepared_windows_persists_both_states_and_prevents_duplicates(
    db_session: AsyncSession,
) -> None:
    shift_session = await _create_session(db_session)
    classifier = StubClassifier(
        model_version="stub-v1", rmssd_threshold=0.03, sma_threshold=2.0
    )

    calm_window = _build_prepared_window(
        shift_session,
        window_start=SESSION_START + timedelta(minutes=5),
        features=FeatureVector(70.0, 0.08, 1.1, 34.0, 0.0),
    )
    stressed_window = _build_prepared_window(
        shift_session,
        window_start=SESSION_START + timedelta(minutes=5, seconds=30),
        features=FeatureVector(104.0, 0.015, 2.4, 35.1, 1.1),
    )
    db_session.add_all([calm_window.record, stressed_window.record])
    await db_session.flush()

    stored = await classify_prepared_windows(
        db_session,
        shift_session,
        [calm_window, stressed_window],
        classifier=classifier,
        request_id="req-1",
    )

    assert len(stored) == 2
    assert stored[0].label == "CALM"
    assert stored[0].stress_prob == pytest.approx(0.10)
    assert stored[0].model_version == "stub-v1"
    assert stored[0].hr_mean == pytest.approx(70.0)
    assert stored[1].label == "STRESSED"
    assert stored[1].stress_prob == pytest.approx(0.90)
    assert calm_window.record.status == "PROCESSED"
    assert stressed_window.record.status == "PROCESSED"

    # Re-processing the same window must create no duplicate classification.
    duplicate_pass = await classify_prepared_windows(
        db_session,
        shift_session,
        [calm_window],
        classifier=classifier,
        request_id="req-2",
    )
    total_rows = await db_session.scalar(
        select(func.count())
        .select_from(Classification)
        .where(Classification.session_id == shift_session.id)
    )
    assert duplicate_pass == []
    assert total_rows == 2


@pytest.mark.asyncio
async def test_latest_classification_is_newest_result_in_active_session_only(
    db_session: AsyncSession,
) -> None:
    shift_session = await _create_session(db_session)
    user = await db_session.get(User, shift_session.user_id)
    assert user is not None
    first_window = SESSION_START + timedelta(minutes=5)
    newest_window = first_window + timedelta(seconds=30)
    db_session.add_all(
        [
            Classification(
                session_id=shift_session.id,
                user_id=user.id,
                window_start=window_start,
                window_end=window_start + timedelta(seconds=60),
                hr_mean=72.0,
                rmssd=0.08,
                sma=1.1,
                temp_mean=34.0,
                temp_delta=0.0,
                label="CALM",
                stress_prob=0.1,
                is_calibrating=False,
                model_version="v1",
            )
            for window_start in (first_window, newest_window)
        ]
    )
    await db_session.flush()

    latest = await get_latest_classification(
        db_session, user, now=SESSION_START + timedelta(minutes=11)
    )

    assert latest is not None
    assert latest.window_start == newest_window
    assert latest.hr_mean == pytest.approx(72.0)

    shift_session.status = "CLOSED"
    shift_session.ended_at = SESSION_START + timedelta(minutes=11)
    assert (
        await get_latest_classification(
            db_session, user, now=SESSION_START + timedelta(minutes=11)
        )
        is None
    )


@pytest.mark.asyncio
async def test_ingest_session_batch_classifies_with_artifact_and_refreshes_baseline(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    shift_session = await _create_session(db_session)
    user = await db_session.get(User, shift_session.user_id)
    assert user is not None

    x_train = np.array(
        [
            [68.0, 0.08, 1.05, 34.0, 0.0],
            [72.0, 0.07, 1.10, 34.1, 0.1],
            [102.0, 0.015, 2.4, 35.2, 1.1],
            [108.0, 0.012, 2.7, 35.4, 1.3],
        ],
        dtype=np.float64,
    )
    y_train = np.array([0, 0, 1, 1])
    rf = RandomForestClassifier(
        n_estimators=10, random_state=42, class_weight="balanced"
    )
    rf.fit(x_train, y_train)
    model_path = tmp_path / "healthnest_model.joblib"
    meta_path = tmp_path / "model_meta.json"
    joblib.dump(rf, model_path)
    meta_path.write_text(
        json.dumps(
            {
                "model_version": "rf-int-v1",
                "feature_order": ["HR_mean", "RMSSD", "SMA", "TEMP_mean", "TEMP_delta"],
                "class_map": {"0": "CALM", "1": "STRESSED"},
            }
        ),
        encoding="utf-8",
    )
    artifact_classifier = ArtifactClassifier.from_paths(model_path, meta_path)

    def fake_extract_features(
        ppg_samples: tuple[int, ...],
        sample_rate_hz: int,
        accelerometer_samples: tuple[tuple[float, float, float], ...],
        temperature_samples: tuple[float, ...],
        baseline_temperature: float | None,
        config: FeatureExtractionConfig,
    ) -> FeatureVector:
        assert baseline_temperature is not None
        return FeatureVector(
            105.0, 0.012, 2.6, 35.3, 35.3 - baseline_temperature
        )

    monkeypatch.setattr(
        "app.services.window_processing.extract_features",
        fake_extract_features,
    )

    fallback_packet_time = SESSION_START + timedelta(minutes=5)
    window_start = SESSION_START + timedelta(minutes=10)
    packets = [
        {
            "timestamp": fallback_packet_time.isoformat(),
            "ppg_raw": [100],
            "accel_x": 0.0,
            "accel_y": 0.0,
            "accel_z": 1.0,
            "temperature": 34.1,
            "spo2": 98.0,
        },
        *[
            {
                "timestamp": (window_start + timedelta(seconds=offset)).isoformat(),
                "ppg_raw": [100] * 1_500,
                "accel_x": 1.0,
                "accel_y": 1.0,
                "accel_z": 0.6,
                "temperature": 35.3,
                "spo2": 98.0,
            }
            for offset in (0, 15, 30, 45)
        ],
    ]
    await ingest_session_batch(
        db_session,
        user,
        shift_session,
        SensorBatchRequest(batch_id=uuid4(), packets=packets),
        now=SESSION_START + timedelta(minutes=11),
        settings=_settings(),
        classifier=artifact_classifier,
        request_id="req-ingest-1",
    )

    stored = await db_session.scalar(
        select(Classification).where(
            Classification.session_id == shift_session.id,
            Classification.window_start == window_start,
        )
    )
    assert stored is not None
    assert stored.label == "STRESSED"
    assert stored.model_version == "rf-int-v1"
    assert stored.temp_delta == pytest.approx(1.2)

    # Late primary baseline packet refreshes the stored classification in place.
    await ingest_session_batch(
        db_session,
        user,
        shift_session,
        SensorBatchRequest(
            batch_id=uuid4(),
            packets=[
                {
                    "timestamp": SESSION_START.isoformat(),
                    "ppg_raw": [100],
                    "accel_x": 0.0,
                    "accel_y": 0.0,
                    "accel_z": 1.0,
                    "temperature": 34.0,
                    "spo2": 98.0,
                }
            ],
        ),
        now=SESSION_START + timedelta(minutes=12),
        settings=_settings(),
        classifier=artifact_classifier,
        request_id="req-ingest-2",
    )

    rows = (
        await db_session.scalars(
            select(Classification).where(
                Classification.session_id == shift_session.id,
                Classification.window_start == window_start,
            )
        )
    ).all()
    assert len(rows) == 1
    assert rows[0].temp_delta == pytest.approx(1.3)
