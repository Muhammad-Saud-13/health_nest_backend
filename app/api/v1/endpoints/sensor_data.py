from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_classifier,
    get_current_user,
    get_db_session,
    get_owned_shift_session,
)
from app.ml.classifier import Classifier
from app.models.user import User
from app.schemas.common import ErrorResponse
from app.schemas.ingestion import (
    BootstrapSensorBatchResponse,
    SensorBatchRequest,
    SensorBatchResponse,
)
from app.services.ingestion import ingest_bootstrap_batch, ingest_session_batch

router = APIRouter(tags=["sensor ingestion"])

INGESTION_ERROR_RESPONSES = {
    400: {
        "model": ErrorResponse,
        "description": "Malformed batch envelope or invalid JSON.",
    },
    401: {
        "model": ErrorResponse,
        "description": "Bearer token is missing, invalid, expired, or revoked.",
    },
    404: {
        "model": ErrorResponse,
        "description": "The session does not exist or is not owned by the caller.",
    },
    409: {
        "model": ErrorResponse,
        "description": (
            "The session is required, is not accepting data, or its write "
            "grace period has expired."
        ),
    },
    413: {
        "model": ErrorResponse,
        "description": "The request body or packet count exceeds its limit.",
    },
    422: {
        "model": ErrorResponse,
        "description": "A path parameter is invalid.",
    },
    500: {
        "model": ErrorResponse,
        "description": "An unexpected or database error occurred.",
    },
    503: {
        "model": ErrorResponse,
        "description": "Sensor data could not be stored temporarily.",
    },
}


@router.post(
    "/me/sensor-data",
    response_model=BootstrapSensorBatchResponse,
    summary="Bootstrap sensor ingestion",
    description=(
        "Use this route when the app has no session ID yet. An active session "
        "is reused; otherwise, the first valid packet must match an unused "
        "roster assignment so the backend can create an AUTO session. The "
        "response includes session_id. Invalid packets are reported "
        "individually; if every packet is invalid, session_id is null and no "
        "batch or session is stored. No unique eligible assignment returns "
        "409 SESSION_REQUIRED. Send at most 50 packets and 1 MiB per request. "
        "Requires a bearer token."
    ),
    response_description=(
        "Per-packet acceptance results and the active or newly created session ID."
    ),
    responses=INGESTION_ERROR_RESPONSES,
)
async def bootstrap_sensor_data(
    request: Request,
    payload: SensorBatchRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    classifier: Annotated[Classifier, Depends(get_classifier)],
) -> BootstrapSensorBatchResponse:
    request_id = getattr(request.state, "request_id", "unknown")
    result = await ingest_bootstrap_batch(
        session,
        current_user,
        payload,
        classifier=classifier,
        request_id=request_id,
    )
    await session.commit()
    return result


@router.post(
    "/me/shift-sessions/{session_id}/sensor-data",
    response_model=SensorBatchResponse,
    summary="Upload a sensor batch",
    description=(
        "Upload one retryable batch to the caller-owned session. Send at most "
        "50 packets and 1 MiB per request. Each packet is validated "
        "independently; accepted packets are persisted and invalid packets "
        "appear in rejected[]. The authenticated user is used for ownership; "
        "client-supplied user IDs are ignored. Closed sessions accept late "
        "data for 24 hours after ended_at. Requires a bearer token."
    ),
    response_description="Accepted, duplicate, and rejected packet counts.",
    responses=INGESTION_ERROR_RESPONSES,
)
async def upload_sensor_data(
    request: Request,
    payload: SensorBatchRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    classifier: Annotated[Classifier, Depends(get_classifier)],
    session_id: Annotated[
        int,
        Path(
            gt=0,
            description="ID of the caller-owned shift session receiving this batch.",
        ),
    ],
) -> SensorBatchResponse:
    # Check ownership before the ingestion service queries a client-supplied ID.
    shift_session = await get_owned_shift_session(
        session_id, current_user, session
    )
    result = await ingest_session_batch(
        session,
        current_user,
        shift_session,
        payload,
        classifier=classifier,
        request_id=getattr(request.state, "request_id", "unknown"),
    )
    await session.commit()
    return result
