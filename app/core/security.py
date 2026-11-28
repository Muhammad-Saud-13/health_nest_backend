from datetime import UTC, datetime, timedelta
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from jose import jwt

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.models.user import User

PASSWORD_HASHER = PasswordHasher()
JWT_ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return PASSWORD_HASHER.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return PASSWORD_HASHER.verify(password_hash, password)
    except (InvalidHashError, VerificationError):
        return False


def _jwt_secret(settings: Settings | None = None) -> str:
    configured_secret = (settings or get_settings()).jwt_secret_key
    if configured_secret is None or len(configured_secret.get_secret_value()) < 32:
        raise AppError(
            code="INTERNAL_CONFIGURATION_ERROR",
            status_code=500,
            message="The service is not configured correctly.",
        )
    return configured_secret.get_secret_value()


def create_access_token(
    user: User, settings: Settings | None = None
) -> tuple[str, datetime]:
    settings = settings or get_settings()
    issued_at = datetime.now(UTC)
    expires_at = issued_at + timedelta(
        minutes=settings.jwt_access_token_expire_minutes
    )
    # FYP-1 issues one expiring token; refresh tokens are deferred to FYP-2.
    claims = {
        "sub": str(user.id),
        "role": user.role,
        "token_version": user.token_version,
        "iat": issued_at,
        "exp": expires_at,
    }
    token = jwt.encode(claims, _jwt_secret(settings), algorithm=JWT_ALGORITHM)
    return token, expires_at


def decode_access_token(
    token: str, settings: Settings | None = None
) -> dict[str, Any]:
    return jwt.decode(
        token,
        _jwt_secret(settings),
        algorithms=[JWT_ALGORITHM],
        options={"require_exp": True, "require_sub": True},
    )
