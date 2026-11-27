"""Admin pages: review shelter applications, approve, reject or suspend."""

import json
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from sqlalchemy import Connection, text

from app.auth import CurrentUser, require_admin, verify_csrf
from app.config import Settings, get_settings
from app.db import get_conn
from app.schemas import ANIMAL_TYPES, CONDITIONS, ORG_TYPES
from app.triage import format_minutes, score_report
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

    # Reports that ran out of search radius without anyone accepting: an admin
    # should find help by phone. Most urgent first.
    now = datetime.now(timezone.utc)
    stuck = []
    for r in conn.execute(text("""
        select id, animal_type, condition, flags, description, area_label, reporter_phone,
               status, created_at, current_radius_km,
               extensions.st_y(location::extensions.geometry) as lat,
               extensions.st_x(location::extensions.geometry) as lng
        from reports
        where needs_admin and status in ('new', 'notified')
    """)).all():
        stuck.append({
            "row": r,
            "animal": ANIMAL_TYPES.get(r.animal_type, r.animal_type),
            "condition": CONDITIONS.get(r.condition, r.condition).lower(),
            "triage": score_report(r.condition, r.flags, r.created_at, now, r.status),
            "waiting": format_minutes((now - r.created_at).total_seconds() / 60),
        })
    stuck.sort(key=lambda item: -item["triage"].score)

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
            "stuck": stuck,
        },
    )


@router.get("/reports/{report_id}/photo")
def admin_report_photo(
    report_id: UUID,
    admin: CurrentUser = Depends(require_admin),
    conn: Connection = Depends(get_conn),
    settings: Settings = Depends(get_settings),
):
    photo_path = conn.execute(
        text("select photo_path from reports where id = :id"), {"id": report_id}
    ).scalar_one_or_none()
    path = settings.upload_dir / photo_path if photo_path else None
    if path is None or not path.is_file():
        raise HTTPException(404, "Photo not found.")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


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
