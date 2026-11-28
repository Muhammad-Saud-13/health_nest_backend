from collections import OrderedDict, deque
from math import ceil
from threading import Lock
from time import monotonic

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import verify_password
from app.models.user import User

MAX_TRACKED_LOGIN_KEYS = 10_000


class LoginRateLimiter:
    def __init__(
        self, max_attempts: int | None = None, window_seconds: int | None = None
    ) -> None:
        settings = get_settings()
        self._max_attempts = (
            settings.login_rate_limit_attempts
            if max_attempts is None
            else max_attempts
        )
        self._window_seconds = (
            settings.login_rate_limit_window_seconds
            if window_seconds is None
            else window_seconds
        )
        self._attempts: OrderedDict[tuple[str, str], deque[float]] = OrderedDict()
        self._lock = Lock()

    def retry_after(self, key: tuple[str, str]) -> int | None:
        now = monotonic()
        with self._lock:
            attempts = self._active_attempts(key, now)
            if len(attempts) < self._max_attempts:
                return None
            return max(
                1,
                ceil(attempts[0] + self._window_seconds - now),
            )

    def record_failure(self, key: tuple[str, str]) -> None:
        now = monotonic()
        with self._lock:
            attempts = self._active_attempts(key, now)
            if not attempts and len(self._attempts) >= MAX_TRACKED_LOGIN_KEYS:
                self._attempts.popitem(last=False)
            attempts.append(now)
            self._attempts[key] = attempts

    def clear(self, key: tuple[str, str]) -> None:
        with self._lock:
            self._attempts.pop(key, None)

    def _active_attempts(
        self, key: tuple[str, str], now: float
    ) -> deque[float]:
        attempts = self._attempts.pop(key, deque())
        while attempts and now - attempts[0] >= self._window_seconds:
            attempts.popleft()
        if attempts:
            self._attempts[key] = attempts
        return attempts


# This process-local limiter is for the single-process FYP-1 demo deployment.
login_rate_limiter = LoginRateLimiter()


async def authenticate_user(
    session: AsyncSession, email: str, password: str
) -> User:
    result = await session.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()
    if user is None or not verify_password(password, user.password_hash):
        raise AppError(
            code="AUTH_INVALID_CREDENTIALS",
            status_code=401,
            message="Email or password is incorrect.",
        )
    if not user.is_active:
        raise AppError(
            code="AUTH_ACCOUNT_INACTIVE",
            status_code=401,
            message="This account is inactive.",
        )
    return user


