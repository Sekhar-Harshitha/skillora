"""Application configuration and structured enterprise logging."""

from functools import lru_cache
import logging
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[3]
BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables and .env."""

    APP_TITLE: str = "Skillora 2.0 — Enterprise Prep & Deploy Portal (Team Nexora)"
    APP_VERSION: str = "2.0.0"
    API_V1_PREFIX: str = "/api/v1"

    DATABASE_URL: str = "postgresql+psycopg://skillora:skillora_enterprise_pw@localhost:5432/skillora_db"
    SQLITE_FALLBACK_URL: str = f"sqlite:///{(BACKEND_DIR / 'skillora.db').as_posix()}"

    ENCRYPTION_KEY: str = "skillora-nexora-aes256-enterprise-key-2026"
    GROQ_API_KEY: str = ""
    WEBHOOK_SECRET: str = "nexora-uc1-uc2-hmac-sha256-secret-2026"
    LMS_WEBHOOK_URL: str = "http://127.0.0.1:8000/api/v1/lms-uc1/webhook-receiver"
    SANDBOX_MODE: str = "local"
    SANDBOX_TIMEOUT_SECONDS: int = 15
    LOG_LEVEL: str = "INFO"

    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"

    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return cached runtime settings."""
    return Settings()


def configure_logging() -> logging.Logger:
    """Configure structured enterprise logging across all application modules."""
    settings = get_settings()
    level = getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S%z",
    )
    return logging.getLogger("skillora")
