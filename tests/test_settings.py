import pytest

from app.core.config import Settings


def test_settings_normalizes_postgresql_url() -> None:
    settings = Settings(database_url="postgresql://user:password@localhost/db")

    assert settings.sqlalchemy_database_url == (
        "postgresql+psycopg://user:password@localhost/db"
    )


def test_settings_preserves_explicit_psycopg_url() -> None:
    settings = Settings(
        database_url="postgresql+psycopg://user:password@localhost/db"
    )

    assert settings.sqlalchemy_database_url.startswith("postgresql+psycopg://")


def test_settings_reads_jwt_and_rate_limits_from_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", "360")
    monkeypatch.setenv("MANUAL_SESSION_DURATION_HOURS", "10")
    monkeypatch.setenv("LOGIN_RATE_LIMIT_ATTEMPTS", "7")
    monkeypatch.setenv("LOGIN_RATE_LIMIT_WINDOW_SECONDS", "600")

    settings = Settings(database_url="postgresql://user:password@localhost/db")

    assert settings.jwt_access_token_expire_minutes == 360
    assert settings.manual_session_duration_hours == 10
    assert settings.login_rate_limit_attempts == 7
    assert settings.login_rate_limit_window_seconds == 600


def test_settings_reads_seed_passwords_as_secrets_from_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SEED_HR_PASSWORD", "hr-demo-password")
    monkeypatch.setenv("SEED_EMPLOYEE_PASSWORD", "employee-demo-password")

    settings = Settings(database_url="postgresql://user:password@localhost/db")

    assert settings.seed_hr_password is not None
    assert settings.seed_hr_password.get_secret_value() == "hr-demo-password"
    assert settings.seed_employee_password is not None
    assert (
        settings.seed_employee_password.get_secret_value()
        == "employee-demo-password"
    )
