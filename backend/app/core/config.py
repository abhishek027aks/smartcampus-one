from functools import lru_cache
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    app_name: str = "SmartCampus One"
    app_version: str = "0.1.0"
    app_env: str = "development"
    database_url: str = "postgresql+psycopg://smartcampus:smartcampus_dev@localhost:5432/smartcampus"
    secret_key: str = "change-this-development-secret"
    access_token_expire_minutes: int = 30
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @model_validator(mode="after")
    def validate_production_settings(self):
        if self.app_env.strip().lower() in {"production", "prod"}:
            if len(self.secret_key) < 32 or self.secret_key == "change-this-development-secret":
                raise ValueError("Production requires a strong SECRET_KEY.")
            if "smartcampus_dev@" in self.database_url:
                raise ValueError("Production requires dedicated database credentials.")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [x.strip() for x in self.cors_origins.split(",") if x.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
