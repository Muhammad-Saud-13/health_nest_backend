from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db_session
from app.models.user import User
from app.schemas.classification import LatestClassificationResponse
from app.services.classification_reads import get_latest_classification

router = APIRouter(prefix="/me/classifications", tags=["classifications"])


@router.get(
    "/latest",
    response_model=LatestClassificationResponse | None,
    summary="Get the latest classification",
    description=(
        "Poll this endpoint after uploading sensor batches. Ingestion responses "
        "report packet acceptance only and do not contain classification results. "
        "The backend returns the newest completed result for the authenticated "
        "user's active shift session; it returns HTTP 200 with null when there "
        "is no active session or no classification is ready yet. Results are "
        "created from complete 60-second windows, advancing every 30 seconds, "
        "after the temperature baseline is ready. Initial calibration can defer "
        "classification for up to the first 10 minutes when fallback readings "
        "are needed. PPG samples must use the configured 100 Hz time base. "
        "Requires a bearer token."
    ),
    response_description=(
        "Latest completed classification, or null until one is available."
    ),
    responses={
        401: {"description": "Bearer token is missing, invalid, expired, or revoked."}
    },
)
async def read_latest_classification(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> LatestClassificationResponse | None:
    classification = await get_latest_classification(session, current_user)
    await session.commit()
    if classification is None:
        return None
    return LatestClassificationResponse.model_validate(classification)
