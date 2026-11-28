from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.api.deps import get_current_user, get_db_session
from app.core.errors import AppError
from app.main import create_app
from app.models.user import User


class Payload(BaseModel):
    value: int


def build_test_app():
    application = create_app()

    @application.post("/test-validation")
    async def validation_endpoint(payload: Payload) -> Payload:
        return payload

    @application.get("/test-app-error")
    async def app_error_endpoint() -> None:
        raise AppError(
            code="SESSION_NOT_FOUND",
            status_code=404,
            message="Shift session was not found.",
        )

    @application.get("/test-auth-error")
    async def auth_error_endpoint() -> None:
        raise HTTPException(status_code=401, detail="Not authenticated")

    @application.get("/test-unexpected")
    async def unexpected_endpoint() -> None:
        raise RuntimeError("internal implementation detail")

    return application


def test_not_found_uses_standard_error_envelope() -> None:
    response = TestClient(build_test_app()).get("/api/v1/missing")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"
    assert response.json()["error"]["details"] == []
    assert response.json()["error"]["request_id"]
    assert response.headers["X-Request-ID"] == response.json()["error"]["request_id"]


def test_method_not_allowed_uses_standard_error_envelope() -> None:
    response = TestClient(build_test_app()).post("/api/v1/health")

    assert response.status_code == 405
    assert response.json()["error"]["code"] == "METHOD_NOT_ALLOWED"


def test_validation_errors_exclude_raw_input() -> None:
    response = TestClient(build_test_app()).post(
        "/test-validation",
        json={"value": "not-an-integer", "password": "do-not-return"},
    )

    assert response.status_code == 422
    body = response.json()["error"]
    assert body["code"] == "VALIDATION_ERROR"
    assert body["details"][0]["field"] == "body.value"
    assert "do-not-return" not in response.text


def test_invalid_json_uses_bad_request_error() -> None:
    response = TestClient(build_test_app()).post(
        "/test-validation",
        content='{"value":',
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_JSON_INVALID"


def test_invalid_sensor_batch_envelope_returns_400() -> None:
    application = create_app()
    application.dependency_overrides[get_current_user] = lambda: User(
        id=1,
        employee_code="EMP-1",
        name="Test Employee",
        email="employee@example.com",
        password_hash="unused",
        role="EMPLOYEE",
        department_id=None,
        plant_id=None,
        designation=None,
        is_active=True,
        token_version=0,
    )

    async def unused_db_session():
        yield None

    application.dependency_overrides[get_db_session] = unused_db_session
    response = TestClient(application).post(
        "/api/v1/me/sensor-data",
        json={"packets": []},
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_SENSOR_BATCH"


def test_invalid_sensor_session_path_remains_422() -> None:
    application = create_app()
    application.dependency_overrides[get_current_user] = lambda: User(
        id=1,
        employee_code="EMP-1",
        name="Test Employee",
        email="employee@example.com",
        password_hash="unused",
        role="EMPLOYEE",
        department_id=None,
        plant_id=None,
        designation=None,
        is_active=True,
        token_version=0,
    )

    async def unused_db_session():
        yield None

    application.dependency_overrides[get_db_session] = unused_db_session
    response = TestClient(application).post(
        "/api/v1/me/shift-sessions/not-an-id/sensor-data",
        json={
            "batch_id": "550e8400-e29b-41d4-a716-446655440000",
            "packets": [],
        },
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_authentication_errors_include_bearer_challenge() -> None:
    response = TestClient(build_test_app()).get("/test-auth-error")

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json()["error"]["code"] == "AUTH_TOKEN_MISSING"


def test_oversized_request_is_rejected_before_route() -> None:
    response = TestClient(build_test_app()).get(
        "/api/v1/health",
        headers={"content-length": "1048577"},
    )

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "INGEST_BATCH_TOO_LARGE"


def test_unexpected_errors_are_safe() -> None:
    response = TestClient(build_test_app(), raise_server_exceptions=False).get(
        "/test-unexpected"
    )

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "internal implementation detail" not in response.text
