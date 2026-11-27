"""App settings, read from environment variables (or a local .env file)."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore")

    database_url: str
    secret_key: str

    # Where uploaded photos are saved during local development.
    upload_dir: Path = PROJECT_ROOT / "uploads"

    # Set to true in production (HTTPS), so the login cookie is never sent over plain HTTP.
    cookie_secure: bool = False

    # Anti-spam limits.
    max_reports_per_ip_per_hour: int = 5
    max_reports_per_phone_per_day: int = 5
    max_login_attempts_per_ip_per_hour: int = 20
    max_shelter_signups_per_ip_per_day: int = 3

    @property
    def sqlalchemy_url(self) -> str:
        # Supabase gives "postgresql://..."; SQLAlchemy needs to be told to use psycopg 3.
        return self.database_url.replace("postgresql://", "postgresql+psycopg://", 1)


@lru_cache
def get_settings() -> Settings:
    return Settings()
