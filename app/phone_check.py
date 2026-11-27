"""Checking that a reporter owns the phone number they typed, with a one-time code.

1. The reporter taps "Send code"; we text a 6-digit code (valid 10 minutes).
2. They type it into the form; the report is only accepted with the right code.
3. Once checked, the same number can send reports for 30 minutes without a new
   code (so fixing a mistake in the form doesn't mean waiting for another SMS).

Only hashes are stored, never the phone number or the code.
"""

import hmac
import secrets

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import JSONResponse
from sqlalchemy import Connection, text

from app.config import Settings, get_settings
from app.db import get_conn
from app.rate_limit import count_hit
from app.schemas import normalise_indian_mobile
from app.security import private_hash
from app.sms import send_sms

router = APIRouter()

CODE_VALID_MINUTES = 10
VERIFIED_FOR_MINUTES = 30
MAX_ATTEMPTS = 5


def _phone_hash(phone: str) -> str:
    return private_hash("otp-phone:" + phone)


def _code_hash(phone_hash: str, code: str) -> str:
    return private_hash(f"otp-code:{phone_hash}:{code}")


def create_code(conn: Connection, phone: str) -> str:
    """Save a new code for this (normalised) phone number and return it."""
    code = f"{secrets.randbelow(1_000_000):06d}"
    phone_hash = _phone_hash(phone)
    conn.execute(
        text("""
            insert into phone_codes (phone_hash, code_hash, expires_at)
            values (:phone_hash, :code_hash, now() + make_interval(mins => :minutes))
        """),
        {"phone_hash": phone_hash, "code_hash": _code_hash(phone_hash, code),
         "minutes": CODE_VALID_MINUTES},
    )
    return code


def recently_verified(conn: Connection, phone: str) -> bool:
    return conn.execute(
        text("""
            select exists (
                select 1 from phone_codes
                where phone_hash = :phone_hash
                  and verified_at > now() - make_interval(mins => :minutes)
            )
        """),
        {"phone_hash": _phone_hash(phone), "minutes": VERIFIED_FOR_MINUTES},
    ).scalar_one()


def check_code(conn: Connection, phone: str, code: str) -> bool:
    """True if `code` is right for this phone (or it was checked recently).

    Each wrong guess counts against the latest code; after 5 it stops working.
    """
    if recently_verified(conn, phone):
        return True
    code = "".join(ch for ch in code if ch.isdigit())
    phone_hash = _phone_hash(phone)
    row = conn.execute(
        text("""
            select id, code_hash from phone_codes
            where phone_hash = :phone_hash and verified_at is null
              and expires_at > now() and attempts < :max_attempts
            order by created_at desc
            limit 1
            for update
        """),
        {"phone_hash": phone_hash, "max_attempts": MAX_ATTEMPTS},
    ).one_or_none()
    if row is None or len(code) != 6:
        return False
    if hmac.compare_digest(row.code_hash, _code_hash(phone_hash, code)):
        conn.execute(text("update phone_codes set verified_at = now() where id = :id"), {"id": row.id})
        return True
    conn.execute(text("update phone_codes set attempts = attempts + 1 where id = :id"), {"id": row.id})
    return False


@router.post("/phone/code")
def send_code(
    request: Request,
    phone: str = Form(default=""),
    conn: Connection = Depends(get_conn),
    settings: Settings = Depends(get_settings),
):
    """Text a code to the number in the form. Answers in JSON for the page's script."""
    try:
        normalised = normalise_indian_mobile(phone)
    except ValueError:
        normalised = None
    if normalised is None:
        return JSONResponse({"ok": False, "message": "Please enter a valid 10-digit mobile number first."}, 422)

    # Limits, so nobody can use the form to flood a number (or our SMS bill) with texts.
    ip_hash = private_hash("otp-ip:" + (request.client.host if request.client else "unknown"))
    too_many = count_hit(conn, ip_hash, "hour") > settings.max_codes_per_ip_per_hour
    too_many |= count_hit(conn, _phone_hash(normalised), "hour") > settings.max_codes_per_phone_per_hour
    if too_many:
        return JSONResponse(
            {"ok": False, "message": "Several codes were sent recently. Please wait a while, or use the last code you got."},
            429,
        )

    if recently_verified(conn, normalised):
        return {"ok": True, "verified": True, "message": "This number is already checked. You can send the report."}

    code = create_code(conn, normalised)
    send_sms(normalised, f"{code} is your Stray Rescue code. It works for {CODE_VALID_MINUTES} minutes.", settings)
    message = f"Code sent to {normalised[:3]} {normalised[3:8]} {normalised[8:]}."
    if settings.sms_provider == "log":
        message += " (Test mode: the code is printed in the server log, not texted.)"
    return {"ok": True, "verified": False, "message": message}
