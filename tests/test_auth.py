from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy.sql import Select

from app.api.deps import (
    get_db_session,
    get_owned_shift_session,
    require_hr,
)
from app.core.config import Settings
from app.core.errors import AppError
from app.core.security import (
    JWT_ALGORITHM,
    create_access_token,
    hash_password,
    verify_password,
)
from app.main import create_app
from app.models.shift import ShiftSession
from app.models.user import User
from app.services.auth import LoginRateLimiter


class FakeResult:
    def __init__(self, value: Any) -> None:
        self.value = value

    def scalar_one_or_none(self) -> Any:
        return self.value


class FakeSession:
    def __init__(
        self, user: User | None, shift_session: ShiftSession | None = None
    ) -> None:
        self.user = user
        self.shift_session = shift_session
        self.statements: list[Select[Any]] = []
        self.commit_count = 0

    async def execute(self, statement: Select[Any]) -> FakeResult:
        self.statements.append(statement)
        entity = statement.column_descriptions[0]["entity"]
        if entity is User:
            return FakeResult(self.user)
        if entity is ShiftSession:
            return FakeResult(self.shift_session)
        raise AssertionError(f"Unexpected query entity: {entity}")

    async def commit(self) -> None:
        self.commit_count += 1


def make_user(*, role: str = "EMPLOYEE", is_active: bool = True) -> User:
    return User(
        id=7,
        employee_code="EMP-7",
        name="Test Employee",
        email="employee@example.com",
        password_hash=hash_password("correct-password"),
        role=role,
        department_id=None,
        plant_id=None,
        designation=None,
        is_active=is_active,
        token_version=0,
    )


def build_client(
    monkeypatch: pytest.MonkeyPatch, user: User
) -> tuple[TestClient, FakeSession, Settings]:
    settings = Settings(
        database_url="postgresql://user:password@localhost/healthnest",
        jwt_secret_key="test-signing-key-that-is-at-least-32-characters",
    )
    monkeypatch.setattr("app.core.security.get_settings", lambda: settings)

    application = create_app()
    session = FakeSession(user)
    monkeypatch.setattr(
        "app.api.v1.endpoints.auth.login_rate_limiter",
        LoginRateLimiter(max_attempts=5, window_seconds=900),
    )

    async def get_test_session():
        yield session

    application.dependency_overrides[get_db_session] = get_test_session

    @application.get("/test-hr")
    async def test_hr_route(
        current_user: Annotated[User, Depends(require_hr)],
    ) -> dict[str, int]:
        return {"id": current_user.id}

    return TestClient(application), session, settings


def test_password_hashing_uses_argon2id_and_rejects_mismatches() -> None:
    password_hash = hash_password("correct-password")

    assert password_hash.startswith("$argon2id$")
    assert verify_password("correct-password", password_hash)
    assert not verify_password("wrong-password", password_hash)
    assert not verify_password("correct-password", "not-a-password-hash")


def test_token_creation_requires_a_configured_signing_secret() -> None:
    user = make_user()
    settings = Settings(
        database_url="postgresql://user:password@localhost/healthnest",
        jwt_secret_key=None,
    )

    with pytest.raises(AppError) as error:
        create_access_token(user, settings)

    assert error.value.code == "INTERNAL_CONFIGURATION_ERROR"


def test_login_returns_contract_user_and_bearer_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = make_user()
    client, _, _ = build_client(monkeypatch, user)

    response = client.post(
        "/api/v1/auth/login",
        json={"email": user.email, "password": "correct-password"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["access_token"]
    assert body["token_type"] == "bearer"
    assert body["user"] == {
        "id": user.id,
        "employee_code": user.employee_code,
        "name": user.name,
        "email": user.email,
        "role": user.role,
        "department_id": user.department_id,
        "plant_id": user.plant_id,
        "designation": user.designation,
        "is_active": user.is_active,
    }
    assert "password_hash" not in body["user"]

    current_user_response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )
    assert current_user_response.status_code == 200
    assert current_user_response.json() == body["user"]


def test_hr_login_and_authorized_route(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = make_user(role="HR")
    client, _, _ = build_client(monkeypatch, user)

    login_response = client.post(
        "/api/v1/auth/login",
        json={"email": user.email, "password": "correct-password"},
    )
    token = login_response.json()["access_token"]
    response = client.get(
        "/test-hr", headers={"Authorization": f"Bearer {token}"}
    )

    assert login_response.status_code == 200
    assert login_response.json()["user"]["role"] == "HR"
    assert response.status_code == 200
    assert response.json() == {"id": user.id}


@pytest.mark.parametrize(
    ("is_active", "password", "error_code"),
    [
        (True, "wrong-password", "AUTH_INVALID_CREDENTIALS"),
        (False, "correct-password", "AUTH_ACCOUNT_INACTIVE"),
        (False, "wrong-password", "AUTH_INVALID_CREDENTIALS"),
    ],
)
def test_invalid_and_inactive_login_errors_are_distinct(
    monkeypatch: pytest.MonkeyPatch,
    is_active: bool,
    password: str,
    error_code: str,
) -> None:
    user = make_user(is_active=is_active)
    client, _, _ = build_client(monkeypatch, user)

    response = client.post(
        "/api/v1/auth/login",
        json={"email": user.email, "password": password},
    )

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json()["error"]["code"] == error_code
    assert "access_token" not in response.json()
    if error_code == "AUTH_ACCOUNT_INACTIVE":
        assert response.json()["error"]["message"] == "This account is inactive."


def test_bearer_validation_and_hr_authorization(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = make_user()
    client, _, settings = build_client(monkeypatch, user)

    missing = client.get("/api/v1/auth/me")
    assert missing.status_code == 401
    assert missing.headers["WWW-Authenticate"] == "Bearer"
    assert missing.json()["error"]["code"] == "AUTH_TOKEN_MISSING"

    invalid = client.get(
        "/api/v1/auth/me", headers={"Authorization": "Bearer not-a-jwt"}
    )
    assert invalid.status_code == 401
    assert invalid.json()["error"]["code"] == "AUTH_TOKEN_INVALID"

    expired_token = jwt.encode(
        {
            "sub": str(user.id),
            "role": user.role,
            "token_version": user.token_version,
            "exp": datetime.now(UTC) - timedelta(seconds=1),
        },
        settings.jwt_secret_key.get_secret_value(),
        algorithm=JWT_ALGORITHM,
    )
    expired = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {expired_token}"},
    )
    assert expired.status_code == 401
    assert expired.json()["error"]["code"] == "AUTH_TOKEN_EXPIRED"

    forbidden = client.get(
        "/test-hr",
        headers={"Authorization": f"Bearer {create_access_token(user, settings)[0]}"},
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "AUTH_FORBIDDEN"


def test_token_version_mismatch_revokes_access(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = make_user()
    client, session, settings = build_client(monkeypatch, user)
    token, _ = create_access_token(user, settings)
    session.user.token_version += 1

    response = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_TOKEN_REVOKED"


def test_inactive_users_cannot_use_previously_issued_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = make_user()
    client, session, settings = build_client(monkeypatch, user)
    token, _ = create_access_token(user, settings)
    session.user.is_active = False

    response = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_TOKEN_REVOKED"


def test_logout_invalidates_the_bearer_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = make_user()
    client, _, _ = build_client(monkeypatch, user)
    login_response = client.post(
        "/api/v1/auth/login",
        json={"email": user.email, "password": "correct-password"},
    )
    token = login_response.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    logout_response = client.post("/api/v1/auth/logout", headers=headers)
    after_logout = client.get("/api/v1/auth/me", headers=headers)

    assert logout_response.status_code == 204
    assert logout_response.content == b""
    assert after_logout.status_code == 401
    assert after_logout.json()["error"]["code"] == "AUTH_TOKEN_REVOKED"


def test_forgot_password_response_does_not_depend_on_email(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _, _ = build_client(monkeypatch, make_user())

    existing = client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "employee@example.com"},
    )
    unknown = client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "unknown@example.com"},
    )

    assert existing.status_code == 200
    assert existing.json() == unknown.json()
    assert existing.json()["message"] == (
        "If the email exists, reset instructions will be sent."
    )


def test_login_rate_limit_returns_retry_after(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = make_user()
    client, _, _ = build_client(monkeypatch, user)
    request = {
        "email": user.email,
        "password": "wrong-password",
    }

    for _ in range(5):
        response = client.post("/api/v1/auth/login", json=request)
        assert response.status_code == 401

    limited = client.post("/api/v1/auth/login", json=request)

    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "RATE_LIMITED"
    assert 1 <= int(limited.headers["Retry-After"]) <= 15 * 60


def test_jwt_expiry_uses_configured_lifetime() -> None:
    user = make_user()
    settings = Settings(
        database_url="postgresql://user:password@localhost/healthnest",
        jwt_secret_key="test-signing-key-that-is-at-least-32-characters",
    )
    token, _ = create_access_token(user, settings)
    claims = jwt.decode(
        token,
        settings.jwt_secret_key.get_secret_value(),
        algorithms=[JWT_ALGORITHM],
    )
    assert claims["exp"] - claims["iat"] == 8 * 60 * 60

    custom_settings = Settings(
        database_url="postgresql://user:password@localhost/healthnest",
        jwt_secret_key="test-signing-key-that-is-at-least-32-characters",
        jwt_access_token_expire_minutes=45,
    )
    custom_token, _ = create_access_token(user, custom_settings)
    custom_claims = jwt.decode(
        custom_token,
        custom_settings.jwt_secret_key.get_secret_value(),
        algorithms=[JWT_ALGORITHM],
    )
    assert custom_claims["exp"] - custom_claims["iat"] == 45 * 60


@pytest.mark.asyncio
async def test_owned_shift_session_query_is_scoped_to_caller() -> None:
    user = make_user()
    shift_session = ShiftSession(id=41, user_id=user.id)
    session = FakeSession(user, shift_session)

    result = await get_owned_shift_session(41, user, session)

    assert result is shift_session
    query = str(session.statements[0].compile(compile_kwargs={"literal_binds": True}))
    assert "shift_sessions.id = 41" in query
    assert f"shift_sessions.user_id = {user.id}" in query


@pytest.mark.asyncio
async def test_unowned_shift_session_is_not_found() -> None:
    user = make_user()
    session = FakeSession(user)

    with pytest.raises(AppError) as error:
        await get_owned_shift_session(41, user, session)

    assert error.value.code == "SESSION_NOT_FOUND"
