"""The phone code check, end to end against the real database (rolled back)."""

import re

import pytest
from sqlalchemy import text

from app import phone_check
from app.config import Settings, get_settings
from app.main import app
from tests.conftest import make_jpeg
from tests.test_reports_api import FORM


@pytest.fixture
def otp_client(client, tmp_path, monkeypatch):
    """The test client with phone codes switched on, and texts captured instead of logged."""
    app.dependency_overrides[get_settings] = lambda: Settings(upload_dir=tmp_path)
    sent = []
    monkeypatch.setattr(phone_check, "send_sms", lambda phone, message, settings: sent.append((phone, message)))
    client.sent = sent
    return client


def request_code(client, phone=FORM["phone"]) -> str:
    resp = client.post("/phone/code", data={"phone": phone})
    assert resp.status_code == 200 and resp.json()["ok"]
    return re.match(r"\d{6}", client.sent[-1][1]).group()


def submit(client, code):
    files = {"photo": ("dog.jpg", make_jpeg(), "image/jpeg")}
    return client.post("/report", data={**FORM, "phone_code": code}, files=files, follow_redirects=False)


def test_report_needs_the_texted_code(otp_client, db_conn):
    resp = submit(otp_client, "")
    assert resp.status_code == 422 and "phone code" in resp.text

    code = request_code(otp_client)
    assert otp_client.sent[-1][0] == "+919876543210"
    assert submit(otp_client, code).status_code == 303

    # Neither the phone number nor the code is stored in plain form.
    row = db_conn.execute(text("""
        select phone_hash, code_hash, verified_at from phone_codes order by id desc limit 1
    """)).one()
    assert row.verified_at is not None
    assert "9876543210" not in row.phone_hash + row.code_hash and code not in row.code_hash


def test_a_checked_number_can_report_again_without_a_new_code(otp_client):
    code = request_code(otp_client)
    assert submit(otp_client, code).status_code == 303
    assert submit(otp_client, "").status_code == 303


def test_wrong_code_is_rejected_and_code_dies_after_five_guesses(otp_client):
    code = request_code(otp_client)
    wrong = f"{(int(code) + 1) % 1_000_000:06d}"
    for _ in range(phone_check.MAX_ATTEMPTS):
        assert submit(otp_client, wrong).status_code == 422
    # Even the right code no longer works: a new one has to be requested.
    assert submit(otp_client, code).status_code == 422


def test_invalid_number_gets_no_code(otp_client):
    resp = otp_client.post("/phone/code", data={"phone": "12345"})
    assert resp.status_code == 422 and not otp_client.sent


def test_codes_per_number_are_limited(otp_client):
    for _ in range(3):
        request_code(otp_client, "91234 56780")
    resp = otp_client.post("/phone/code", data={"phone": "91234 56780"})
    assert resp.status_code == 429 and len(otp_client.sent) == 3


def test_form_shows_the_code_box(otp_client):
    page = otp_client.get("/")
    assert 'name="phone_code"' in page.text and 'id="send-code-btn"' in page.text
