from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db_session
from app.core.config import get_settings
from app.models.user import User
from app.schemas.shift import ShiftSessionResponse, ShiftSessionStartRequest
from app.services.shift_sessions import (
    end_shift_session,
    get_active_shift_session,
    start_manual_shift_session,
)

router = APIRouter(prefix="/me/shift-sessions", tags=["shift sessions"])


@router.get(
    "/active",
    response_model=ShiftSessionResponse | None,
)
async def read_active_shift_session(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ShiftSessionResponse | None:
    shift_session = await get_active_shift_session(session, current_user)
    await session.commit()
    if shift_session is None:
        return None
    return ShiftSessionResponse.model_validate(shift_session)


@router.post(
    "",
    response_model=ShiftSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def start_shift_session(
    payload: ShiftSessionStartRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ShiftSessionResponse:
    shift_session = await start_manual_shift_session(
        session,
        current_user,
        shift_type_id=payload.shift_type_id,
        settings=get_settings(),
    )
    await session.commit()
    return ShiftSessionResponse.model_validate(shift_session)


@router.post(
    "/{session_id}/end",
    response_model=ShiftSessionResponse,
)
async def end_shift_session_route(
    session_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ShiftSessionResponse:
    shift_session = await end_shift_session(
        session,
        current_user,
        session_id,
        settings=get_settings(),
    )
    await session.commit()
    return ShiftSessionResponse.model_validate(shift_session)
