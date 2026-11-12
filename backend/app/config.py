"""Application settings, read from environment variables (see .env.example)."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="TALLY_", extra="ignore")

    # SQLite for local development and tests; PostgreSQL URL in production.
    database_url: str = "sqlite:///./tally.db"
    # Secret used to sign session tokens. MUST be overridden in production.
    secret_key: str = "dev-only-insecure-key-change-me-in-production"
    # REQ-AUTH-03: sessions expire after 7 days of inactivity (token is re-issued on use).
    session_days: int = 7
    # Origin of the React client allowed by CORS (NFR / 3.4).
    frontend_origin: str = "http://localhost:5173"


@lru_cache
def get_settings() -> Settings:
    return Settings()
