"""Shared test setup.

Unit tests run anywhere. Tests marked as needing the database use the real
Supabase database from .env, but each one runs inside a transaction that is
rolled back afterwards, so nothing is left behind.
"""

import os
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import ValidationError
from sqlalchemy import create_engine

# Tests use their own hashing key.
os.environ["SECRET_KEY"] = "test-secret-key"
os.environ["RUN_BACKGROUND_JOBS"] = "false"   # tests run the jobs themselves

from app.config import Settings, get_settings  # noqa: E402

try:
    HAVE_DB = bool(get_settings().database_url)
except ValidationError:
    # No .env yet: give the app a dummy URL so imports work; DB tests will skip.
    os.environ["DATABASE_URL"] = "postgresql://unused@localhost/unused"
    get_settings.cache_clear()
    HAVE_DB = False

from app.db import get_conn  # noqa: E402
from app.main import app  # noqa: E402


def make_jpeg(width=800, height=600, with_exif=False) -> bytes:
    img = Image.new("RGB", (width, height), (120, 90, 60))
    buf = BytesIO()
    if with_exif:
        exif = Image.Exif()
        exif[0x0110] = "TestPhone Model X"  # camera model tag
        img.save(buf, format="JPEG", exif=exif)
    else:
        img.save(buf, format="JPEG")
    return buf.getvalue()


@pytest.fixture
def db_conn():
    """A database connection whose changes are always rolled back."""
    if not HAVE_DB:
        pytest.skip("No DATABASE_URL in .env, so database tests are skipped")
    engine = create_engine(get_settings().sqlalchemy_url)
    try:
        conn = engine.connect()
    except Exception as exc:
        pytest.skip(f"Could not connect to the database: {exc}")
    trans = conn.begin()
    try:
        yield conn
    finally:
        trans.rollback()
        conn.close()
        engine.dispose()


@pytest.fixture
def client(db_conn, tmp_path):
    """A test browser that talks to the app, using the rolled-back connection."""
    # Phone codes are tested on their own (test_phone_check.py), so other tests skip them.
    test_settings = Settings(upload_dir=tmp_path, max_reports_per_ip_per_hour=3,
                             phone_verification=False)
    app.dependency_overrides[get_conn] = lambda: db_conn
    app.dependency_overrides[get_settings] = lambda: test_settings
    with TestClient(app) as c:
        c.upload_dir = tmp_path
        yield c
    app.dependency_overrides.clear()
