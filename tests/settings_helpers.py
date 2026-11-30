from typing import Any

from app.core.config import Settings


def build_test_settings(**overrides: Any) -> Settings:
    """Prefer the configured PostgreSQL test URL for test-created settings."""
    settings = Settings(database_url="postgresql://test:test@localhost/test")
    database_url = (
        settings.sqlalchemy_test_database_url
        or settings.sqlalchemy_database_url
    )
    return Settings(database_url=database_url, **overrides)
