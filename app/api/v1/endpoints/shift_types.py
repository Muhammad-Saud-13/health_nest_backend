from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db_session
from app.models.user import User
from app.schemas.shift import ShiftTypeResponse
from app.services.shift_sessions import list_user_shift_types

router = APIRouter(prefix="/me/shift-types", tags=["shift sessions"])


@router.get("", response_model=list[ShiftTypeResponse])
async def read_shift_types(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[ShiftTypeResponse]:
    shift_types = await list_user_shift_types(session, current_user)
    return [
        ShiftTypeResponse.model_validate(shift_type)
        for shift_type in shift_types
    ]
