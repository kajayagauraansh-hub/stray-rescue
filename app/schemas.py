"""What a valid report looks like, and friendly messages when it isn't."""

import re
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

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
    phone: str | None = None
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
    def normalise_phone(cls, value: str | None) -> str | None:
        """Accept '98765 43210', '+91-98765-43210', '098765...' -> '+919876543210'."""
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


# One plain-language message per field, shown above the form.
FRIENDLY_ERRORS = {
    "animal_type": "Please choose the type of animal.",
    "condition": "Please choose the animal's condition.",
    "description": "Please describe the animal and situation in a few words (up to 1000 characters).",
    "latitude": "Please set the animal's location on the map (inside India).",
    "longitude": "Please set the animal's location on the map (inside India).",
    "location_accuracy_m": "Please set the animal's location on the map again.",
    "landmark": "Please keep the landmark under 200 characters.",
    "phone": "Please enter a 10-digit Indian mobile number, or leave it blank.",
}


def friendly_errors(exc: ValidationError) -> list[str]:
    messages = []
    for err in exc.errors():
        msg = FRIENDLY_ERRORS.get(str(err["loc"][0]), "Please check the form and try again.")
        if msg not in messages:
            messages.append(msg)
    return messages
