"""App settings, read from environment variables (or a local .env file)."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore")

    # repr=False keeps secrets out of error messages and logs.
    database_url: str = Field(repr=False)
    secret_key: str = Field(repr=False)

    # Where photos were saved before they moved into the database (migration 007).
    upload_dir: Path = PROJECT_ROOT / "uploads"

    # Set to true in production (HTTPS), so the login cookie is never sent over plain HTTP.
    cookie_secure: bool = False

    # Private demo: when set, only visitors who opened /?key=<this> can use the site
    # (see access.py), and every page shows a "private demo" banner. Empty = open site.
    access_key: str = Field(default="", repr=False)

    # Anti-spam limits.
    max_reports_per_ip_per_hour: int = 5
    max_reports_per_phone_per_day: int = 5
    max_login_attempts_per_ip_per_hour: int = 20
    max_shelter_signups_per_ip_per_day: int = 3

    # Phone check: reporters must type a code sent to their number before a report
    # is accepted. SMS_PROVIDER "log" prints the code in the server log (test mode).
    phone_verification: bool = True
    sms_provider: str = "log"
    max_codes_per_phone_per_hour: int = 3
    max_codes_per_ip_per_hour: int = 10

    # Escalation: search radii tried in order, and how long to wait for someone
    # to accept before widening. After the last radius, an admin is alerted.
    escalation_radii_km: list[float] = [5, 10, 25]
    escalate_after_minutes: int = 20
    # How many different shelters must flag a report as fake before it is closed.
    false_report_threshold: int = 2

    # Background jobs (sending emails, escalating). Tests switch this off.
    run_background_jobs: bool = True
    jobs_interval_seconds: int = 10

    # Email. With no SMTP_HOST set, emails are printed in the server log instead of sent.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = Field(default="", repr=False)
    email_from: str = "Stray Rescue <alerts@example.com>"
    # Used to build links in emails.
    public_base_url: str = "http://localhost:8000"

    @property
    def sqlalchemy_url(self) -> str:
        # Supabase gives "postgresql://..."; SQLAlchemy needs to be told to use psycopg 3.
        return self.database_url.replace("postgresql://", "postgresql+psycopg://", 1)


@lru_cache
def get_settings() -> Settings:
    return Settings()
