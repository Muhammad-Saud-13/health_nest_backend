from typing import Any

from pydantic import ValidationError

from app.core.config import Settings, get_settings


def build_test_settings(**overrides: Any) -> Settings:
    """Prefer TEST_DATABASE_URL from .env, falling back to DATABASE_URL."""
    try:
        settings = get_settings()
    except ValidationError:
        settings = Settings(database_url="postgresql://test:test@localhost/test")
    database_url = (
        settings.sqlalchemy_test_database_url
        or settings.sqlalchemy_database_url
    )
    return Settings(database_url=database_url, **overrides)
