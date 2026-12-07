import json
from datetime import UTC, datetime, timedelta
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.ml.classifier import Classifier, get_cached_classifier
from app.models.sensor import IngestionBatch, SensorPacket
from app.models.shift import ShiftSession
from app.models.user import User
from app.schemas.ingestion import (
    BootstrapSensorBatchResponse,
    SensorBatchRequest,
    SensorBatchResponse,
    SensorPacketInput,
    SensorPacketRejection,
    ValidatedSensorPacket,
)
from app.services.classification import classify_prepared_windows
from app.services.shift_sessions import (
    ensure_session_accepts_write,
    get_or_start_auto_shift_session,
)
from app.services.window_processing import record_ready_windows

FUTURE_TIMESTAMP_TOLERANCE = timedelta(minutes=5)


def _rejection(
    index: int,
    code: str,
    message: str,
) -> SensorPacketRejection:
    return SensorPacketRejection(index=index, code=code, message=message)


def validate_sensor_packet(
    raw_packet: object,
    index: int,
    *,
    now: datetime,
    settings: Settings,
) -> tuple[ValidatedSensorPacket | None, SensorPacketRejection | None]:
    if not isinstance(raw_packet, dict):
        return None, _rejection(
            index, "PACKET_PAYLOAD_INVALID", "Packet must be a JSON object."
        )

    try:
        serialized_size = len(
            json.dumps(raw_packet, separators=(",", ":"), allow_nan=False).encode(
                "utf-8"
            )
        )
    except (TypeError, ValueError):
        return None, _rejection(
            index, "PACKET_PAYLOAD_INVALID", "Packet contains invalid JSON values."
        )
    if serialized_size > settings.max_request_body_bytes:
        return None, _rejection(
            index,
            "PACKET_PAYLOAD_TOO_LARGE",
            "Packet exceeds the maximum request size.",
        )

    try:
        packet = SensorPacketInput.model_validate(raw_packet)
    except ValidationError as exc:
        fields = {str(error["loc"][0]) for error in exc.errors() if error["loc"]}
        if "timestamp" in fields:
            code, message = (
                "PACKET_TIMESTAMP_INVALID",
                "Timestamp must be a valid ISO 8601 value with a timezone.",
            )
        elif "ppg_raw" in fields:
            code, message = (
                "PACKET_PPG_INVALID",
                "PPG samples must be a non-empty array of integers.",
            )
        elif fields.intersection({"accel_x", "accel_y", "accel_z"}):
            code, message = (
                "PACKET_ACCEL_INVALID",
                "Accelerometer values must be finite numbers.",
            )
        elif "temperature" in fields:
            code, message = (
                "PACKET_TEMPERATURE_INVALID",
                "Temperature must be a finite number.",
            )
        elif "spo2" in fields:
            code, message = (
                "PACKET_SPO2_INVALID",
                "SpO2 must be 0, null, or between 1 and 100.",
            )
        else:
            code, message = (
                "PACKET_PAYLOAD_INVALID",
                "Packet fields do not match the sensor data contract.",
            )
        return None, _rejection(index, code, message)

    captured_at = packet.timestamp.astimezone(UTC)
    current_time = now.astimezone(UTC)
    if captured_at > current_time + FUTURE_TIMESTAMP_TOLERANCE:
        return None, _rejection(
            index,
            "PACKET_TIMESTAMP_FUTURE",
            "Timestamp exceeds the allowed future clock skew.",
        )
    if captured_at < current_time - timedelta(
        hours=settings.sensor_packet_retention_hours
    ):
        return None, _rejection(
            index,
            "PACKET_TIMESTAMP_TOO_OLD",
            "Timestamp is older than the raw-packet retention window.",
        )

    return (
        ValidatedSensorPacket(
            timestamp=captured_at,
            ppg_raw=packet.ppg_raw,
            accel_x=packet.accel_x,
            accel_y=packet.accel_y,
            accel_z=packet.accel_z,
            temperature=packet.temperature,
            spo2=None if packet.spo2 == 0 else packet.spo2,
        ),
        None,
    )


def validate_sensor_batch(
    payload: SensorBatchRequest,
    *,
    now: datetime,
    settings: Settings,
) -> tuple[list[ValidatedSensorPacket], list[SensorPacketRejection]]:
    _validate_batch_limits(payload, settings)

    valid_packets: list[ValidatedSensorPacket] = []
    rejected: list[SensorPacketRejection] = []
    for index, raw_packet in enumerate(payload.packets):
        packet, error = validate_sensor_packet(
            raw_packet, index, now=now, settings=settings
        )
        if error is not None:
            rejected.append(error)
        elif packet is not None:
            valid_packets.append(packet)
    return valid_packets, rejected


def _validate_batch_limits(
    payload: SensorBatchRequest,
    settings: Settings,
) -> None:
    if not payload.packets:
        raise AppError(
            code="INVALID_SENSOR_BATCH",
            status_code=400,
            message="A sensor batch must contain at least one packet.",
        )
    if len(payload.packets) > settings.max_sensor_packets_per_batch:
        raise AppError(
            code="INGEST_BATCH_TOO_LARGE",
            status_code=413,
            message="The sensor batch contains too many packets.",
        )

async def _find_batch(
    session: AsyncSession,
    user_id: int,
    batch_id: UUID,
) -> IngestionBatch | None:
    result = await session.execute(
        select(IngestionBatch)
        .where(
            IngestionBatch.user_id == user_id,
            IngestionBatch.batch_id == batch_id,
        )
        .with_for_update()
    )
    return result.scalar_one_or_none()


def _duplicate_result(
    stored: IngestionBatch,
) -> SensorBatchResponse:
    # Previously accepted packets are now duplicates; replay original rejections
    # so the app does not mistake invalid items for successfully synced items.
    return SensorBatchResponse(
        batch_id=stored.batch_id,
        accepted=0,
        duplicates=stored.accepted_count + stored.duplicate_count,
        rejected=stored.rejected_items,
    )


async def _claim_batch(
    session: AsyncSession,
    *,
    batch_id: UUID,
    user_id: int,
    session_id: int,
) -> tuple[IngestionBatch, bool]:
    # Claim the idempotency key before inserting packets so concurrent retries
    # cannot create a second batch or persist a different partial result.
    statement = (
        pg_insert(IngestionBatch)
        .values(
            batch_id=batch_id,
            user_id=user_id,
            session_id=session_id,
            accepted_count=0,
            duplicate_count=0,
            rejected_count=0,
            rejected_items=[],
        )
        .on_conflict_do_nothing(
            index_elements=[
                IngestionBatch.user_id,
                IngestionBatch.batch_id,
            ]
        )
        .returning(IngestionBatch.id)
    )
    inserted_id = (await session.execute(statement)).scalar_one_or_none()
    if inserted_id is None:
        existing = await _find_batch(session, user_id, batch_id)
        if existing is None:
            raise AppError(
                code="INGEST_STORAGE_UNAVAILABLE",
                status_code=503,
                message="Sensor data could not be stored. Try again later.",
            )
        return existing, False

    result = await session.execute(
        select(IngestionBatch).where(IngestionBatch.id == inserted_id)
    )
    return result.scalar_one(), True


async def _persist_batch(
    session: AsyncSession,
    user: User,
    shift_session: ShiftSession,
    payload: SensorBatchRequest,
    valid_packets: list[ValidatedSensorPacket],
    rejected: list[SensorPacketRejection],
    *,
    received_at: datetime,
    settings: Settings,
) -> SensorBatchResponse:
    stored, is_new = await _claim_batch(
        session,
        batch_id=payload.batch_id,
        user_id=user.id,
        session_id=shift_session.id,
    )
    if not is_new:
        return _duplicate_result(stored)

    accepted = 0
    duplicates = 0
    seen_timestamps: set[datetime] = set()
    for packet in valid_packets:
        if packet.timestamp in seen_timestamps:
            duplicates += 1
            continue
        seen_timestamps.add(packet.timestamp)

        statement = (
            pg_insert(SensorPacket)
            .values(
                session_id=shift_session.id,
                user_id=user.id,
                captured_at=packet.timestamp,
                ppg_raw=packet.ppg_raw,
                accel_x=packet.accel_x,
                accel_y=packet.accel_y,
                accel_z=packet.accel_z,
                temperature=packet.temperature,
                spo2=packet.spo2,
                expires_at=received_at
                + timedelta(hours=settings.sensor_packet_retention_hours),
            )
            .on_conflict_do_nothing(
                index_elements=[
                    SensorPacket.session_id,
                    SensorPacket.captured_at,
                ]
            )
            .returning(SensorPacket.id)
        )
        inserted_id = (await session.execute(statement)).scalar_one_or_none()
        if inserted_id is None:
            duplicates += 1
        else:
            accepted += 1

    stored.accepted_count = accepted
    stored.duplicate_count = duplicates
    stored.rejected_count = len(rejected)
    stored.rejected_items = [
        item.model_dump(mode="json") for item in rejected
    ]
    await session.flush()

    return SensorBatchResponse(
        batch_id=payload.batch_id,
        accepted=accepted,
        duplicates=duplicates,
        rejected=rejected,
    )


async def _process_persisted_windows(
    session: AsyncSession,
    shift_session: ShiftSession,
    valid_packets: list[ValidatedSensorPacket],
    *,
    now: datetime,
    settings: Settings,
    classifier: Classifier | None,
    request_id: str,
) -> None:
    prepared_windows = await record_ready_windows(
        session,
        shift_session,
        valid_packets,
        now=now,
        settings=settings,
        request_id=request_id,
    )
    if any(window.features is not None for window in prepared_windows):
        active_classifier = classifier or get_cached_classifier(settings)
        await classify_prepared_windows(
            session,
            shift_session,
            prepared_windows,
            classifier=active_classifier,
            request_id=request_id,
        )


async def ingest_session_batch(
    session: AsyncSession,
    user: User,
    shift_session: ShiftSession,
    payload: SensorBatchRequest,
    *,
    now: datetime | None = None,
    settings: Settings | None = None,
    classifier: Classifier | None = None,
    request_id: str = "unknown",
) -> SensorBatchResponse:
    configuration = settings or get_settings()
    received_at = (now or datetime.now(UTC)).astimezone(UTC)
    _validate_batch_limits(payload, configuration)

    existing = await _find_batch(session, user.id, payload.batch_id)
    if existing is not None:
        return _duplicate_result(existing)

    accepted_session = await ensure_session_accepts_write(
        session,
        user,
        shift_session.id,
        now=received_at,
        settings=configuration,
    )
    valid_packets, rejected = validate_sensor_batch(
        payload, now=received_at, settings=configuration
    )
    response = await _persist_batch(
        session,
        user,
        accepted_session,
        payload,
        valid_packets,
        rejected,
        received_at=received_at,
        settings=configuration,
    )
    await _process_persisted_windows(
        session,
        accepted_session,
        valid_packets,
        now=received_at,
        settings=configuration,
        classifier=classifier,
        request_id=request_id,
    )
    return response


async def ingest_bootstrap_batch(
    session: AsyncSession,
    user: User,
    payload: SensorBatchRequest,
    *,
    now: datetime | None = None,
    settings: Settings | None = None,
    classifier: Classifier | None = None,
    request_id: str = "unknown",
) -> BootstrapSensorBatchResponse:
    configuration = settings or get_settings()
    received_at = (now or datetime.now(UTC)).astimezone(UTC)
    _validate_batch_limits(payload, configuration)

    existing = await _find_batch(session, user.id, payload.batch_id)
    if existing is not None:
        result = _duplicate_result(existing)
        return BootstrapSensorBatchResponse(
            batch_id=result.batch_id,
            session_id=existing.session_id,
            accepted=result.accepted,
            duplicates=result.duplicates,
            rejected=result.rejected,
        )

    valid_packets, rejected = validate_sensor_batch(
        payload, now=received_at, settings=configuration
    )
    if not valid_packets:
        return BootstrapSensorBatchResponse(
            batch_id=payload.batch_id,
            session_id=None,
            accepted=0,
            duplicates=0,
            rejected=rejected,
        )

    shift_session = await get_or_start_auto_shift_session(
        session,
        user,
        valid_packets[0].timestamp,
        now=received_at,
        settings=configuration,
    )
    accepted_session = await ensure_session_accepts_write(
        session,
        user,
        shift_session.id,
        now=received_at,
        settings=configuration,
    )
    result = await _persist_batch(
        session,
        user,
        accepted_session,
        payload,
        valid_packets,
        rejected,
        received_at=received_at,
        settings=configuration,
    )
    await _process_persisted_windows(
        session,
        accepted_session,
        valid_packets,
        now=received_at,
        settings=configuration,
        classifier=classifier,
        request_id=request_id,
    )
    return BootstrapSensorBatchResponse(
        batch_id=result.batch_id,
        session_id=accepted_session.id,
        accepted=result.accepted,
        duplicates=result.duplicates,
        rejected=result.rejected,
    )
