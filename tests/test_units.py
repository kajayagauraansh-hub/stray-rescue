"""Tests that don't need the database."""

from io import BytesIO

import pytest
from PIL import Image
from pydantic import ValidationError

from app.photos import PhotoError, clean_photo
from app.schemas import ReportIn
from app.security import hash_token, new_tracking_token, private_hash
from tests.conftest import make_jpeg

VALID = {
    "animal_type": "dog",
    "condition": "injured",
    "description": "Brown dog limping near the market",
    "latitude": "12.9716",
    "longitude": "77.5946",
    "phone": "9876543210",
}


# ---------- Form validation ----------

def test_valid_report_is_accepted():
    r = ReportIn(**VALID)
    assert r.latitude == pytest.approx(12.9716)
    assert r.phone == "+919876543210"


@pytest.mark.parametrize("raw", ["9876543210", "+91 98765 43210", "91-9876543210", "09876543210"])
def test_phone_numbers_are_normalised(raw):
    assert ReportIn(**{**VALID, "phone": raw}).phone == "+919876543210"


@pytest.mark.parametrize("raw", ["12345", "5876543210", "+1 415 555 0100"])
def test_bad_phone_numbers_are_rejected(raw):
    with pytest.raises(ValidationError):
        ReportIn(**{**VALID, "phone": raw})


def test_phone_is_required():
    with pytest.raises(ValidationError):
        ReportIn(**{**VALID, "phone": "   "})
    with pytest.raises(ValidationError):
        ReportIn(**{k: v for k, v in VALID.items() if k != "phone"})


def test_location_outside_india_is_rejected():
    with pytest.raises(ValidationError):
        ReportIn(**{**VALID, "latitude": "51.5", "longitude": "-0.12"})  # London


def test_unknown_condition_is_rejected():
    with pytest.raises(ValidationError):
        ReportIn(**{**VALID, "condition": "healthy"})


def test_too_short_description_is_rejected():
    with pytest.raises(ValidationError):
        ReportIn(**{**VALID, "description": " ok "})


# ---------- Photos ----------

def test_photo_metadata_is_removed():
    cleaned = clean_photo(make_jpeg(with_exif=True))
    assert len(Image.open(BytesIO(make_jpeg(with_exif=True))).getexif()) > 0  # sanity check
    assert len(Image.open(BytesIO(cleaned)).getexif()) == 0


def test_large_photo_is_resized():
    cleaned = Image.open(BytesIO(clean_photo(make_jpeg(4000, 3000))))
    assert max(cleaned.size) == 1600


def test_missing_photo_is_rejected():
    with pytest.raises(PhotoError):
        clean_photo(b"")


def test_non_image_is_rejected():
    with pytest.raises(PhotoError):
        clean_photo(b"this is not an image")


# ---------- Tokens and hashes ----------

def test_tracking_tokens_are_unique_and_hashed():
    a, b = new_tracking_token(), new_tracking_token()
    assert a != b
    assert hash_token(a) != a and len(hash_token(a)) == 64


def test_private_hash_is_stable_and_hides_value():
    assert private_hash("phone:+919876543210") == private_hash("phone:+919876543210")
    assert "9876543210" not in private_hash("phone:+919876543210")


# ---------- Status tracker ----------

def test_tracker_marks_earlier_steps_done():
    from app.reports import tracker_steps
    states = [state for _, state in tracker_steps("notified")]
    assert states == ["done", "current", "todo", "todo"]


def test_tracker_all_done_when_handled():
    from app.reports import tracker_steps
    assert all(state == "done" for _, state in tracker_steps("handled"))


def test_no_tracker_for_closed_reports():
    from app.reports import tracker_steps
    assert tracker_steps("false") == []
