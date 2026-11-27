"""What a valid report looks like, and friendly messages when it isn't."""

import re
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator
from pydantic_core import PydanticCustomError

# Labels shown on the form. The keys are what we store in the database.
ANIMAL_TYPES = {"dog": "Dog", "cat": "Cat", "cow": "Cow / cattle", "bird": "Bird", "other": "Other"}

CONDITIONS = {
    "injured": "Injured",
    "sick": "Sick",
    "abandoned": "Abandoned",
    "mother_with_young": "Mother with puppies / kittens",
    "other": "Other",
}

# Quick yes/no questions. Triage (Step 4) will use these to score urgency.
FLAGS = {
    "bleeding": "Bleeding",
    "cant_walk": "Can't stand or walk",
    "hit_by_vehicle": "Hit by a vehicle",
    "in_danger": "In traffic or other danger",
    "very_young": "Very young animal",
}

# Rough box around India, to catch a pin dropped in the wrong place.
INDIA_LAT = (6.0, 37.5)
INDIA_LNG = (68.0, 97.5)

INDIAN_MOBILE = re.compile(r"[6-9]\d{9}")


class ReportIn(BaseModel):
    animal_type: Literal["dog", "cat", "cow", "bird", "other"]
    condition: Literal["injured", "sick", "abandoned", "mother_with_young", "other"]
    description: str = Field(min_length=5, max_length=1000)
    latitude: float = Field(ge=INDIA_LAT[0], le=INDIA_LAT[1])
    longitude: float = Field(ge=INDIA_LNG[0], le=INDIA_LNG[1])
    location_accuracy_m: int | None = Field(default=None, ge=0)
    landmark: str | None = Field(default=None, max_length=200)
    phone: str          # required, to discourage fake reports; only the accepting rescuer sees it
    flags: dict[str, bool] = {}

    @field_validator("description", "landmark", mode="before")
    @classmethod
    def strip_text(cls, value):
        # Trim spaces; an empty box becomes None ("not given").
        if isinstance(value, str):
            value = value.strip() or None
        return value

    @field_validator("location_accuracy_m", mode="before")
    @classmethod
    def blank_accuracy_is_none(cls, value):
        if value in ("", None):
            return None
        return round(float(value))

    @field_validator("phone", mode="before")
    @classmethod
    def normalise_phone(cls, value: str | None) -> str:
        phone = normalise_indian_mobile(value)
        if phone is None:
            raise ValueError("phone is required")
        return phone


def normalise_indian_mobile(value: str | None) -> str | None:
    """Accept '98765 43210', '+91-98765-43210', '098765...' -> '+919876543210'. Blank -> None."""
    if value is None or not value.strip():
        return None
    digits = re.sub(r"\D", "", value)
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if not INDIAN_MOBILE.fullmatch(digits):
        raise ValueError("not an Indian mobile number")
    return "+91" + digits


# ---------- Shelter applications ----------

ORG_TYPES = {
    "shelter": "Animal shelter",
    "rescuer": "Independent rescuer / rescue team",
    "vet": "Veterinary clinic",
}

# A simple sanity check, not full email validation; the admin reviews every application.
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


class ShelterApplication(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    org_type: Literal["shelter", "rescuer", "vet"]
    contact_name: str = Field(min_length=2, max_length=120)
    phone: str
    email: str = Field(max_length=200)
    password: str = Field(min_length=10, max_length=200)
    password_confirm: str
    address: str = Field(min_length=5, max_length=300)
    latitude: float = Field(ge=INDIA_LAT[0], le=INDIA_LAT[1])
    longitude: float = Field(ge=INDIA_LNG[0], le=INDIA_LNG[1])
    service_radius_km: float = Field(gt=0, le=100)
    species_accepted: list[Literal["dog", "cat", "cow", "bird", "other"]] = Field(min_length=1)
    capacity_total: int = Field(ge=0, le=10000)
    capacity_available: int = Field(ge=0, le=10000)
    registration_number: str | None = Field(default=None, max_length=100)
    website_or_social: str | None = Field(default=None, max_length=300)
    about: str | None = Field(default=None, max_length=1000)

    @field_validator("name", "contact_name", "address", "registration_number",
                     "website_or_social", "about", mode="before")
    @classmethod
    def strip_text(cls, value):
        if isinstance(value, str):
            value = value.strip() or None
        return value

    @field_validator("phone", mode="before")
    @classmethod
    def phone_required(cls, value):
        phone = normalise_indian_mobile(value)
        if phone is None:
            raise ValueError("phone is required")
        return phone

    @field_validator("email", mode="before")
    @classmethod
    def check_email(cls, value: str):
        value = (value or "").strip().lower()
        if not EMAIL.fullmatch(value):
            raise ValueError("not an email address")
        return value

    @model_validator(mode="after")
    def check_pairs(self):
        if self.password != self.password_confirm:
            raise PydanticCustomError("password_mismatch", "passwords differ", {})
        if self.capacity_available > self.capacity_total:
            raise PydanticCustomError("capacity_mismatch", "free > total", {})
        return self


SHELTER_ERRORS = {
    "name": "Please enter your organisation's name.",
    "org_type": "Please choose what kind of organisation you are.",
    "contact_name": "Please enter a contact person's name.",
    "phone": "Please enter a 10-digit Indian mobile number.",
    "email": "Please enter a valid email address.",
    "password": "Please choose a password of at least 10 characters.",
    "password_confirm": "Please type your password again to confirm it.",
    "password_mismatch": "The two passwords don't match.",
    "address": "Please enter your address.",
    "latitude": "Please set your location on the map (inside India).",
    "longitude": "Please set your location on the map (inside India).",
    "service_radius_km": "Please enter how far you can travel, between 1 and 100 km.",
    "species_accepted": "Please tick at least one type of animal you can take.",
    "capacity_total": "Please enter your total number of spaces (0 or more).",
    "capacity_available": "Please enter how many spaces are free right now (0 or more).",
    "capacity_mismatch": "Free spaces can't be more than total spaces.",
    "registration_number": "Please keep the registration number under 100 characters.",
    "website_or_social": "Please keep the website or social link under 300 characters.",
    "about": "Please keep the description under 1000 characters.",
}


# One plain-language message per field, shown above the form.
FRIENDLY_ERRORS = {
    "animal_type": "Please choose the type of animal.",
    "condition": "Please choose the animal's condition.",
    "description": "Please describe the animal and situation in a few words (up to 1000 characters).",
    "latitude": "Please set the animal's location on the map (inside India).",
    "longitude": "Please set the animal's location on the map (inside India).",
    "location_accuracy_m": "Please set the animal's location on the map again.",
    "landmark": "Please keep the landmark under 200 characters.",
    "phone": "Please enter your 10-digit mobile number, so the rescuer can call you for directions.",
}


def friendly_errors(exc: ValidationError, messages_by_field: dict = FRIENDLY_ERRORS) -> list[str]:
    messages = []
    for err in exc.errors():
        # Field errors are keyed by field name; whole-form checks by their error type.
        key = str(err["loc"][0]) if err["loc"] else err["type"]
        msg = messages_by_field.get(key, "Please check the form and try again.")
        if msg not in messages:
            messages.append(msg)
    return messages
