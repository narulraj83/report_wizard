"""Application configuration loaded from environment variables / .env."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_DIR = BACKEND_DIR.parent


def _resolve(path_value: str) -> Path:
    p = Path(path_value)
    if not p.is_absolute():
        p = (BACKEND_DIR / p).resolve()
    return p


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(BACKEND_DIR / ".env"), extra="ignore")

    APP_NAME: str = "CLMS Dynamic Report Wizard"
    ENVIRONMENT: str = "development"
    DATABASE_URL: str = "sqlite:///../storage/clms_reports.db"

    JWT_SECRET_KEY: str = "dev-only-secret-change-me"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480

    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    EXPORT_DIR: str = "../exports"
    EXPORT_CHUNK_SIZE: int = 2000
    MAX_PREVIEW_PAGE_SIZE: int = 500

    AI_PROVIDER: str = "rules"
    OPENAI_API_KEY: str = ""
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"
    OPENAI_MODEL: str = "gpt-4o-mini"
    AI_TIMEOUT_SECONDS: int = 45

    SCHEDULER_ENABLED: bool = True
    SCHEDULER_POLL_SECONDS: int = 60
    SCHEDULE_MAX_RETRIES: int = 2

    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_USE_TLS: bool = True
    SMTP_FROM: str = "reports@clms.local"

    COMPANY_NAME: str = "CLMS Demo Industries Ltd"

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def database_url(self) -> str:
        url = self.DATABASE_URL
        prefix = "sqlite:///"
        if url.startswith(prefix) and not url.startswith("sqlite:///:memory:"):
            path = _resolve(url[len(prefix):])
            path.parent.mkdir(parents=True, exist_ok=True)
            return f"{prefix}{path.as_posix()}"
        return url

    @property
    def export_dir(self) -> Path:
        p = _resolve(self.EXPORT_DIR)
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def outbox_dir(self) -> Path:
        p = PROJECT_DIR / "storage" / "outbox"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def ai_enabled(self) -> bool:
        return self.AI_PROVIDER.lower() == "openai" and bool(self.OPENAI_API_KEY)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
