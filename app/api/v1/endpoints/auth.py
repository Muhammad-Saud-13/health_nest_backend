from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db_session
from app.core.errors import AppError
from app.core.security import create_access_token
from app.models.user import User
from app.schemas.auth import (
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    LoginRequest,
    TokenResponse,
    UserResponse,
)
from app.services.auth import (
    authenticate_user,
    login_rate_limiter,
)

router = APIRouter(prefix="/auth", tags=["authentication"])


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> TokenResponse:
    client_ip = request.client.host if request.client is not None else "unknown"
    rate_limit_key = (str(payload.email).casefold(), client_ip)
    retry_after = login_rate_limiter.retry_after(rate_limit_key)
    if retry_after is not None:
        raise AppError(
            code="RATE_LIMITED",
            status_code=429,
            message="Too many requests. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    try:
        user = await authenticate_user(
            session, str(payload.email), payload.password.get_secret_value()
        )
    except AppError as exc:
        if exc.code in {"AUTH_INVALID_CREDENTIALS", "AUTH_ACCOUNT_INACTIVE"}:
            login_rate_limiter.record_failure(rate_limit_key)
        raise

    access_token, expires_at = create_access_token(user)
    login_rate_limiter.clear(rate_limit_key)
    return TokenResponse(
        access_token=access_token,
        expires_at=expires_at,
        user=UserResponse.model_validate(user),
    )


@router.get("/me", response_model=UserResponse)
async def read_current_user(
    current_user: Annotated[User, Depends(get_current_user)],
) -> UserResponse:
    return UserResponse.model_validate(current_user)


@router.post(
    "/logout",
    status_code=204,
    response_class=Response,
)
async def logout(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    current_user.token_version += 1
    await session.commit()
    return Response(status_code=204)


@router.post("/forgot-password", response_model=ForgotPasswordResponse)
async def forgot_password(
    payload: ForgotPasswordRequest,
) -> ForgotPasswordResponse:
    del payload
    return ForgotPasswordResponse(
        message="If the email exists, reset instructions will be sent."
    )
