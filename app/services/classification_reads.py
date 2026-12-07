from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.classification import Classification
from app.models.user import User
from app.services.shift_sessions import get_active_shift_session


async def get_latest_classification(
    session: AsyncSession,
    user: User,
    *,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> Classification | None:
    """Return the newest classification in the caller's active session."""
    active_session = await get_active_shift_session(
        session,
        user,
        now=now,
        settings=settings,
    )
    if active_session is None:
        return None

    result = await session.scalars(
        select(Classification)
        .where(
            Classification.user_id == user.id,
            Classification.session_id == active_session.id,
        )
        .order_by(
            Classification.window_end.desc(),
            Classification.window_start.desc(),
        )
        .limit(1)
    )
    return result.first()
