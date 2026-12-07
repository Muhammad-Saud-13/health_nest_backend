"""FastAPI route dependencies."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose.exceptions import ExpiredSignatureError, JWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_db_session
from app.core.errors import AppError
from app.core.security import decode_access_token
from app.ml.classifier import Classifier, get_cached_classifier
from app.models.shift import ShiftSession
from app.models.user import User

bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(bearer_scheme)
    ],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> User:
    if credentials is None:
        raise AppError(
            code="AUTH_TOKEN_MISSING",
            status_code=401,
            message="Authentication is required.",
        )

    try:
        claims = decode_access_token(credentials.credentials)
    except ExpiredSignatureError as exc:
        raise AppError(
            code="AUTH_TOKEN_EXPIRED",
            status_code=401,
            message="Authentication has expired.",
        ) from exc
    except JWTError as exc:
        raise AppError(
            code="AUTH_TOKEN_INVALID",
            status_code=401,
            message="Authentication is invalid.",
        ) from exc

    subject = claims.get("sub")
    role = claims.get("role")
    token_version = claims.get("token_version")
    if (
        not isinstance(subject, str)
        or not subject.isdecimal()
        or not isinstance(role, str)
        or role not in {"HR", "EMPLOYEE"}
        or isinstance(token_version, bool)
        or not isinstance(token_version, int)
    ):
        raise AppError(
            code="AUTH_TOKEN_INVALID",
            status_code=401,
            message="Authentication is invalid.",
        )

    result = await session.execute(select(User).where(User.id == int(subject)))
    user = result.scalar_one_or_none()
    if (
        user is None
        or not user.is_active
        or user.token_version != token_version
        or user.role != role
    ):
        raise AppError(
            code="AUTH_TOKEN_REVOKED",
            status_code=401,
            message="Authentication has been revoked.",
        )
    return user


async def require_hr(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    if current_user.role != "HR":
        raise AppError(
            code="AUTH_FORBIDDEN",
            status_code=403,
            message="You are not allowed to perform this action.",
        )
    return current_user


async def get_owned_shift_session(
    session_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ShiftSession:
    result = await session.execute(
        select(ShiftSession).where(
            ShiftSession.id == session_id,
            ShiftSession.user_id == current_user.id,
        )
    )
    shift_session = result.scalar_one_or_none()
    if shift_session is None:
        raise AppError(
            code="SESSION_NOT_FOUND",
            status_code=404,
            message="Shift session was not found.",
        )
    return shift_session


def get_classifier(request: Request) -> Classifier:
    """Return the startup-loaded classifier, or lazily load if lifespan skipped."""
    classifier = getattr(request.app.state, "classifier", None)
    if classifier is None:
        classifier = get_cached_classifier(get_settings())
        request.app.state.classifier = classifier
    return classifier


__all__ = [
    "AsyncIterator",
    "AsyncSession",
    "get_classifier",
    "get_current_user",
    "get_db_session",
    "get_owned_shift_session",
    "require_hr",
]
