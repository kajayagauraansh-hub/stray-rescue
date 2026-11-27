"""Admin pages: review shelter applications, approve, reject or suspend."""

import json
from uuid import UUID

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import Connection, text

from app.auth import CurrentUser, require_admin, verify_csrf
from app.db import get_conn
from app.schemas import ANIMAL_TYPES, ORG_TYPES
from app.templating import templates

router = APIRouter(prefix="/admin")

# Which decisions are allowed from which status, and the status they lead to.
DECISIONS = {
    "approve":   ({"pending", "rejected", "suspended"}, "approved"),
    "reject":    ({"pending"}, "rejected"),
    "suspend":   ({"approved"}, "suspended"),
}
NOTE_REQUIRED = {"reject", "suspend"}   # the shelter deserves to know why

SECTIONS = [
    ("pending", "Waiting for review"),
    ("approved", "Approved"),
    ("suspended", "Suspended"),
    ("rejected", "Rejected"),
]


@router.get("", response_class=HTMLResponse)
def admin_home(
    request: Request,
    admin: CurrentUser = Depends(require_admin),
    conn: Connection = Depends(get_conn),
):
    rows = conn.execute(text("""
        select s.id, s.name, s.org_type, s.contact_name, s.phone, s.email, s.address,
               extensions.st_y(s.location::extensions.geometry) as lat,
               extensions.st_x(s.location::extensions.geometry) as lng,
               s.service_radius_km, s.species_accepted, s.capacity_total, s.capacity_available,
               s.registration_number, s.website_or_social, s.about,
               s.status, s.applied_at, s.reviewed_at, s.review_note, r.email as reviewed_by_email
        from shelters s
        left join staff_users r on r.id = s.reviewed_by
        order by s.applied_at asc
    """)).all()

    grouped = {status: [] for status, _ in SECTIONS}
    for row in rows:
        grouped[row.status].append(row)

    return templates.TemplateResponse(
        request,
        "admin.html",
        {
            "admin": admin,
            "sections": SECTIONS,
            "grouped": grouped,
            "org_types": ORG_TYPES,
            "animal_types": ANIMAL_TYPES,
            "decisions": DECISIONS,
            "message": request.query_params.get("done"),
        },
    )


@router.post("/shelters/{shelter_id}/decision", dependencies=[Depends(verify_csrf)])
def decide(
    shelter_id: UUID,
    decision: str = Form(...),
    note: str = Form(default=""),
    admin: CurrentUser = Depends(require_admin),
    conn: Connection = Depends(get_conn),
):
    if decision not in DECISIONS:
        raise HTTPException(400, "Unknown decision.")
    note = note.strip() or None
    if decision in NOTE_REQUIRED and not note:
        raise HTTPException(400, "Please add a short note explaining why.")

    allowed_from, new_status = DECISIONS[decision]
    # Only change the status if it's still in an allowed state, so two admins
    # clicking at once can't, say, approve a shelter that was just rejected.
    row = conn.execute(
        text("""
            update shelters
            set status = :new_status, reviewed_at = now(), reviewed_by = :admin_id, review_note = :note
            where id = :id and status = any(:allowed_from)
            returning name
        """),
        {"new_status": new_status, "admin_id": admin.id, "note": note,
         "id": shelter_id, "allowed_from": list(allowed_from)},
    ).one_or_none()
    if row is None:
        raise HTTPException(409, "This shelter's status changed in the meantime. Please refresh and check again.")

    conn.execute(
        text("""
            insert into events (shelter_id, actor_type, actor_id, event_type, data)
            values (:shelter_id, 'admin', :admin_id, :event_type, cast(:data as jsonb))
        """),
        {"shelter_id": shelter_id, "admin_id": str(admin.id),
         "event_type": f"shelter_{new_status}", "data": json.dumps({"note": note})},
    )
    return RedirectResponse(f"/admin?done={new_status}", status_code=303)
