import logging
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.ml.features import (
    FeatureExtractionConfig,
    FeatureExtractionError,
    FeatureVector,
    InsufficientSamplesError,
    SignalQualityError,
    calculate_temperature_baseline,
    extract_features,
)
from app.models.processing import ProcessingWindow
from app.models.sensor import SensorPacket
from app.models.shift import ShiftSession
from app.schemas.ingestion import ValidatedSensorPacket

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SensorWindowSamples:
    window_start: datetime
    window_end: datetime
    ppg_samples: tuple[int, ...]
    accelerometer_samples: tuple[tuple[float, float, float], ...]
    temperature_samples: tuple[float, ...]

    @property
    def ppg_sample_count(self) -> int:
        return len(self.ppg_samples)

    @property
    def accelerometer_sample_count(self) -> int:
        return len(self.accelerometer_samples)

    @property
    def temperature_sample_count(self) -> int:
        return len(self.temperature_samples)


@dataclass(frozen=True)
class PreparedSensorWindow:
    record: ProcessingWindow
    samples: SensorWindowSamples
    features: FeatureVector | None = None
    baseline_refreshed: bool = False


def candidate_window_starts(
    session_started_at: datetime,
    packets: Sequence[ValidatedSensorPacket],
    settings: Settings,
) -> list[datetime]:
    """Find session-anchored windows intersected by the packets' PPG samples."""
    session_start = session_started_at.astimezone(UTC)
    window_duration = timedelta(seconds=settings.window_seconds)
    step_seconds = settings.window_step_seconds
    candidates: set[datetime] = set()

    for packet in packets:
        packet_start = packet.timestamp.astimezone(UTC)
        packet_end = packet_start + timedelta(
            seconds=len(packet.ppg_raw) / settings.ppg_sample_rate_hz
        )
        first_index = max(
            0,
            math.floor(
                (
                    (packet_start - session_start).total_seconds()
                    - settings.window_seconds
                )
                / step_seconds
            )
            + 1,
        )
        last_index = math.floor(
            (packet_end - session_start).total_seconds() / step_seconds
        )
        for index in range(first_index, last_index + 1):
            window_start = session_start + timedelta(seconds=index * step_seconds)
            window_end = window_start + window_duration
            if window_start < packet_end and packet_start < window_end:
                candidates.add(window_start)

    return sorted(candidates)


def assemble_sensor_window(
    packets: Sequence[SensorPacket],
    *,
    window_start: datetime,
    window_end: datetime,
    sample_rate_hz: int,
) -> SensorWindowSamples:
    """Build ordered PPG samples and sensor observations for one time window."""
    start = window_start.astimezone(UTC)
    end = window_end.astimezone(UTC)
    ppg_by_time: dict[datetime, int] = {}
    accelerometer_samples: list[tuple[float, float, float]] = []
    temperature_samples: list[float] = []

    for packet in packets:
        captured_at = packet.captured_at.astimezone(UTC)
        packet_end = captured_at + timedelta(
            seconds=len(packet.ppg_raw) / sample_rate_hz
        )
        if captured_at < end and packet_end > start:
            for index, value in enumerate(packet.ppg_raw):
                sample_time = captured_at + timedelta(
                    microseconds=round(index * 1_000_000 / sample_rate_hz)
                )
                if start <= sample_time < end:
                    # Ordered persisted packets make the first copy deterministic.
                    ppg_by_time.setdefault(sample_time, value)

        if start <= captured_at < end:
            accelerometer_samples.append(
                (packet.accel_x, packet.accel_y, packet.accel_z)
            )
            if packet.temperature is not None:
                temperature_samples.append(packet.temperature)

    ordered_ppg = tuple(
        ppg_by_time[sample_time] for sample_time in sorted(ppg_by_time)
    )
    return SensorWindowSamples(
        window_start=start,
        window_end=end,
        ppg_samples=ordered_ppg,
        accelerometer_samples=tuple(accelerometer_samples),
        temperature_samples=tuple(temperature_samples),
    )


def is_window_data_complete(
    samples: SensorWindowSamples,
    settings: Settings,
) -> bool:
    expected_ppg_samples = settings.window_seconds * settings.ppg_sample_rate_hz
    minimum_ppg_samples = math.ceil(expected_ppg_samples * 0.9)
    return (
        samples.ppg_sample_count >= minimum_ppg_samples
        and samples.accelerometer_sample_count > 0
        and samples.temperature_sample_count > 0
    )


async def _update_temperature_baseline(
    session: AsyncSession,
    shift_session: ShiftSession,
    *,
    now: datetime,
) -> bool:
    """Update the baseline only after its fixed capture interval has elapsed."""
    shift_start = shift_session.started_at.astimezone(UTC)
    primary_end = shift_start + timedelta(minutes=5)
    fallback_end = shift_start + timedelta(minutes=10)
    current_time = now.astimezone(UTC)
    if current_time < primary_end:
        return False

    result = await session.execute(
        select(SensorPacket.captured_at, SensorPacket.temperature)
        .where(
            SensorPacket.session_id == shift_session.id,
            SensorPacket.captured_at >= shift_start,
            SensorPacket.captured_at < fallback_end,
            SensorPacket.temperature.is_not(None),
        )
        .order_by(SensorPacket.captured_at, SensorPacket.id)
    )
    observations = [
        (captured_at, temperature)
        for captured_at, temperature in result.all()
        if temperature is not None
    ]

    baseline_offset_seconds = 0
    baseline_status = "DONE"
    try:
        baseline_temperature = calculate_temperature_baseline(
            observations,
            shift_start,
        )
    except InsufficientSamplesError:
        if current_time < fallback_end:
            return False
        try:
            baseline_temperature = calculate_temperature_baseline(
                observations,
                shift_start,
                calibration_offset_seconds=300,
            )
        except InsufficientSamplesError:
            return False
        baseline_offset_seconds = 300
        baseline_status = "FALLBACK"

    baseline_start = shift_start + timedelta(
        seconds=baseline_offset_seconds
    )
    baseline_window_end = baseline_start + timedelta(minutes=5)
    baseline_window_count = sum(
        baseline_start <= captured_at < baseline_window_end
        for captured_at, _ in observations
    )
    baseline_changed = (
        shift_session.baseline_status != baseline_status
        or shift_session.baseline_temp != baseline_temperature
    )
    shift_session.baseline_temp = baseline_temperature
    shift_session.baseline_status = baseline_status
    shift_session.baseline_window_count = baseline_window_count
    return baseline_changed


def _feature_failure_code(error: FeatureExtractionError) -> str:
    if isinstance(error, InsufficientSamplesError):
        return "FEATURE_INSUFFICIENT_SAMPLES"
    if isinstance(error, SignalQualityError):
        return "FEATURE_SIGNAL_QUALITY"
    return "FEATURE_EXTRACTION_FAILED"


async def record_ready_windows(
    session: AsyncSession,
    shift_session: ShiftSession,
    new_packets: Sequence[ValidatedSensorPacket],
    *,
    now: datetime,
    settings: Settings,
    request_id: str,
) -> list[PreparedSensorWindow]:
    """Persist complete-window outcomes and return feature handoffs for T-13."""
    baseline_changed = await _update_temperature_baseline(
        session,
        shift_session,
        now=now,
    )
    now_utc = now.astimezone(UTC)
    completed_starts = {
        start
        for start in candidate_window_starts(
            shift_session.started_at, new_packets, settings
        )
        if start + timedelta(seconds=settings.window_seconds) <= now_utc
    }

    # A late baseline can unblock windows assembled earlier while calibration
    # was pending, so include those records even if this batch is unrelated.
    if shift_session.baseline_status != "PENDING":
        pending_result = await session.execute(
            select(ProcessingWindow.window_start).where(
                ProcessingWindow.session_id == shift_session.id,
                ProcessingWindow.status == "READY",
                ProcessingWindow.is_calibrating.is_(True),
                ProcessingWindow.window_end <= now_utc,
            )
        )
        completed_starts.update(pending_result.scalars().all())

    # If delayed primary readings replace a fallback baseline, refresh already
    # prepared windows so the classifier receives features from the new mean.
    if baseline_changed:
        refresh_result = await session.execute(
            select(ProcessingWindow.window_start).where(
                ProcessingWindow.session_id == shift_session.id,
                ProcessingWindow.status.in_(("READY", "PROCESSED")),
                ProcessingWindow.window_end <= now_utc,
            )
        )
        completed_starts.update(refresh_result.scalars().all())

    if not completed_starts:
        await session.flush()
        return []

    earliest_start = min(completed_starts)
    latest_end = max(completed_starts) + timedelta(
        seconds=settings.window_seconds
    )
    longest_packet_samples = await session.scalar(
        select(func.max(func.cardinality(SensorPacket.ppg_raw))).where(
            SensorPacket.session_id == shift_session.id
        )
    )
    longest_packet_duration = timedelta(
        seconds=(longest_packet_samples or 0) / settings.ppg_sample_rate_hz
    )
    # Include packets that begin before a window but still overlap its start.
    result = await session.execute(
        select(SensorPacket)
        .where(
            SensorPacket.session_id == shift_session.id,
            SensorPacket.captured_at >= earliest_start - longest_packet_duration,
            SensorPacket.captured_at < latest_end,
        )
        .order_by(SensorPacket.captured_at, SensorPacket.id)
    )
    persisted_packets = result.scalars().all()
    prepared_windows: list[PreparedSensorWindow] = []

    for start in sorted(completed_starts):
        end = start + timedelta(seconds=settings.window_seconds)
        samples = assemble_sensor_window(
            persisted_packets,
            window_start=start,
            window_end=end,
            sample_rate_hz=settings.ppg_sample_rate_hz,
        )
        if (
            samples.ppg_sample_count == 0
            and samples.accelerometer_sample_count == 0
            and samples.temperature_sample_count == 0
        ):
            continue

        is_ready = is_window_data_complete(samples, settings)
        status = "READY" if is_ready else "INSUFFICIENT_DATA"
        existing_result = await session.execute(
            select(ProcessingWindow).where(
                ProcessingWindow.session_id == shift_session.id,
                ProcessingWindow.window_start == start,
            )
        )
        record = existing_result.scalar_one_or_none()
        was_processed = record is not None and record.status == "PROCESSED"
        if was_processed and not baseline_changed:
            continue
        if record is None:
            record = ProcessingWindow(
                session_id=shift_session.id,
                window_start=start,
                window_end=end,
                status=status,
                ppg_sample_count=samples.ppg_sample_count,
                accelerometer_sample_count=samples.accelerometer_sample_count,
                temperature_sample_count=samples.temperature_sample_count,
                is_calibrating=shift_session.baseline_status == "PENDING",
            )
            session.add(record)
        else:
            record.window_end = end
            record.status = status
            record.ppg_sample_count = samples.ppg_sample_count
            record.accelerometer_sample_count = (
                samples.accelerometer_sample_count
            )
            record.temperature_sample_count = samples.temperature_sample_count
            record.is_calibrating = shift_session.baseline_status == "PENDING"
            record.failure_code = None

        if is_ready:
            features = None
            if not record.is_calibrating:
                try:
                    features = extract_features(
                        samples.ppg_samples,
                        settings.ppg_sample_rate_hz,
                        samples.accelerometer_samples,
                        samples.temperature_samples,
                        shift_session.baseline_temp,
                        FeatureExtractionConfig(
                            window_seconds=settings.window_seconds
                        ),
                    )
                except FeatureExtractionError as error:
                    record.status = "FAILED"
                    record.failure_code = _feature_failure_code(error)
                    logger.warning(
                        "Sensor window feature extraction failed "
                        "request_id=%s session_id=%s window_start=%s "
                        "failure_code=%s",
                        request_id,
                        shift_session.id,
                        start.isoformat(),
                        record.failure_code,
                    )
                else:
                    record.status = "READY"

            if record.status != "FAILED":
                logger.info(
                    "Sensor window ready request_id=%s session_id=%s "
                    "window_start=%s ppg_samples=%d accelerometer_samples=%d "
                    "temperature_samples=%d calibrating=%s features_ready=%s",
                    request_id,
                    shift_session.id,
                    start.isoformat(),
                    samples.ppg_sample_count,
                    samples.accelerometer_sample_count,
                    samples.temperature_sample_count,
                    record.is_calibrating,
                    features is not None,
                )
            prepared_windows.append(
                PreparedSensorWindow(
                    record=record,
                    samples=samples,
                    features=features,
                    baseline_refreshed=was_processed and baseline_changed,
                )
            )
        else:
            record.failure_code = "WINDOW_INSUFFICIENT_DATA"
            logger.debug(
                "Sensor window incomplete request_id=%s session_id=%s "
                "window_start=%s ppg_samples=%d accelerometer_samples=%d "
                "temperature_samples=%d",
                request_id,
                shift_session.id,
                start.isoformat(),
                samples.ppg_sample_count,
                samples.accelerometer_sample_count,
                samples.temperature_sample_count,
            )

    await session.flush()
    return prepared_windows
