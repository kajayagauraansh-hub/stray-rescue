"""Shelters apply to join. New applications wait for an admin to approve them."""

import json

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import ValidationError
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

from app.auth import hash_password, log_in, verify_csrf
from app.config import Settings, get_settings
from app.db import get_conn
from app.rate_limit import count_hit
from app.schemas import ANIMAL_TYPES, ORG_TYPES, SHELTER_ERRORS, ShelterApplication, friendly_errors
from app.security import private_hash
from app.templating import templates

router = APIRouter()

# Form fields that are refilled after an error (never the passwords).
REFILL_FIELDS = [
    "name", "org_type", "contact_name", "phone", "email", "address", "latitude", "longitude",
    "service_radius_km", "capacity_total", "capacity_available",
    "registration_number", "website_or_social", "about",
]


def render_join(request: Request, values: dict, errors: list[str], status_code: int = 200):
    return templates.TemplateResponse(
        request,
        "join.html",
        {"values": values, "errors": errors, "org_types": ORG_TYPES, "animal_types": ANIMAL_TYPES},
        status_code=status_code,
    )


@router.get("/shelters/join", response_class=HTMLResponse)
def join_page(request: Request):
    return render_join(request, {"species_accepted": [], "service_radius_km": "10"}, [])


@router.post("/shelters/join", response_class=HTMLResponse, dependencies=[Depends(verify_csrf)])
async def join(
    request: Request,
    conn: Connection = Depends(get_conn),
    settings: Settings = Depends(get_settings),
):
    form = await request.form()
    values = {field: form.get(field, "") for field in REFILL_FIELDS}
    values["species_accepted"] = form.getlist("species_accepted")

    def fail(errors: list[str], status: int = 422):
        return render_join(request, values, errors, status)

    try:
        app = ShelterApplication(
            **values,
            password=form.get("password", ""),
            password_confirm=form.get("password_confirm", ""),
        )
    except ValidationError as exc:
        return fail(friendly_errors(exc, SHELTER_ERRORS))

    # Slow down fake applications: a few per IP address per day.
    ip_hash = private_hash("join-ip:" + (request.client.host if request.client else "unknown"))
    if count_hit(conn, ip_hash, "day") > settings.max_shelter_signups_per_ip_per_day:
        return fail(["Too many applications from this connection today. Please try again tomorrow."], 429)

    taken = conn.execute(
        text("select 1 from staff_users where lower(email) = :email"), {"email": app.email}
    ).first()
    if taken:
        return fail(["An account with this email already exists. Please log in instead."], 409)

    # A savepoint lets us undo just these inserts if the email was taken meanwhile.
    try:
        with conn.begin_nested():
            shelter_id = conn.execute(
                text("""
                    insert into shelters (
                        name, org_type, contact_name, phone, email, address, location,
                        service_radius_km, species_accepted, capacity_total, capacity_available,
                        registration_number, website_or_social, about
                    ) values (
                        :name, :org_type, :contact_name, :phone, :email, :address,
                        cast(extensions.st_setsrid(extensions.st_makepoint(:lng, :lat), 4326)
                             as extensions.geography),
                        :radius, :species, :total, :available,
                        :registration_number, :website_or_social, :about
                    )
                    returning id
                """),
                {
                    "name": app.name, "org_type": app.org_type, "contact_name": app.contact_name,
                    "phone": app.phone, "email": app.email, "address": app.address,
                    "lng": app.longitude, "lat": app.latitude,
                    "radius": app.service_radius_km, "species": list(app.species_accepted),
                    "total": app.capacity_total, "available": app.capacity_available,
                    "registration_number": app.registration_number,
                    "website_or_social": app.website_or_social, "about": app.about,
                },
            ).scalar_one()

            user_id = conn.execute(
                text("""
                    insert into staff_users (email, password_hash, role, shelter_id)
                    values (:email, :password_hash, 'shelter', :shelter_id)
                    returning id
                """),
                {"email": app.email, "password_hash": hash_password(app.password), "shelter_id": shelter_id},
            ).scalar_one()
    except IntegrityError:
        # Someone registered the same email at the same moment.
        return fail(["An account with this email already exists. Please log in instead."], 409)

    conn.execute(
        text("""
            insert into events (shelter_id, actor_type, actor_id, event_type, data)
            values (:shelter_id, 'shelter', :user_id, 'shelter_applied', cast(:data as jsonb))
        """),
        {
            "shelter_id": shelter_id,
            "user_id": str(user_id),
            "data": json.dumps({
                "org_type": app.org_type,
                "species_accepted": list(app.species_accepted),
                "capacity_total": app.capacity_total,
                "capacity_available": app.capacity_available,
                "service_radius_km": app.service_radius_km,
            }),
        },
    )

    log_in(request, user_id)
    return RedirectResponse("/dashboard?welcome=1", status_code=303)
