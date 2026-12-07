from functools import lru_cache
from typing import Literal

from pydantic import Field, PostgresDsn, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.ml.artifacts import DEFAULT_METADATA_PATH, DEFAULT_MODEL_PATH


class Settings(BaseSettings):
    app_name: str = "HealthNest Backend"
    app_env: str = "development"
    api_prefix: str = "/api/v1"
    database_url: PostgresDsn
    test_database_url: PostgresDsn | None = None
    jwt_secret_key: SecretStr | None = None
    jwt_access_token_expire_minutes: int = Field(default=480, gt=0)
    manual_session_duration_hours: int = Field(default=8, gt=0)
    login_rate_limit_attempts: int = Field(default=5, gt=0)
    login_rate_limit_window_seconds: int = Field(default=900, gt=0)
    seed_hr_password: SecretStr | None = None
    seed_employee_password: SecretStr | None = None
    organization_timezone: str = "Asia/Karachi"
    ppg_sample_rate_hz: int = Field(default=100, gt=0)
    window_seconds: int = Field(default=60, gt=0)
    window_step_seconds: int = Field(default=30, gt=0)
    max_sensor_packets_per_batch: int = Field(default=50, gt=0)
    sensor_packet_retention_hours: int = Field(default=48, gt=0)
    max_request_body_bytes: int = Field(default=1_048_576, gt=0)
    ml_classifier_mode: Literal["stub", "artifact"] = "artifact"
    ml_model_path: str = str(DEFAULT_MODEL_PATH)
    ml_model_meta_path: str = str(DEFAULT_METADATA_PATH)
    ml_stub_model_version: str = "stub-v1"
    ml_stub_rmssd_threshold: float = Field(default=0.03, gt=0)
    ml_stub_sma_threshold: float = Field(default=2.0, gt=0)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    @property
    def sqlalchemy_database_url(self) -> str:
        url = str(self.database_url)
        if url.startswith("postgresql://"):
            return url.replace("postgresql://", "postgresql+psycopg://", 1)
        return url

    @property
    def sqlalchemy_test_database_url(self) -> str | None:
        if self.test_database_url is None:
            return None
        url = str(self.test_database_url)
        if url.startswith("postgresql://"):
            return url.replace("postgresql://", "postgresql+psycopg://", 1)
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()
