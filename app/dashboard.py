"""The shelter dashboard: approval status, incoming reports and quick capacity updates."""

import json
from uuid import UUID

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from sqlalchemy import Connection, text

from app.auth import CurrentUser, require_shelter_user, verify_csrf
from app.config import Settings, get_settings
from app.db import get_conn
from app import responses
from app.incoming import accepted_reports, incoming_reports, visible_report
from app.photos import load_photo
from app.schemas import ANIMAL_TYPES, ORG_TYPES
from app.templating import templates

router = APIRouter(prefix="/dashboard")

STATUS_MESSAGES = {
    "pending": "Your application is being reviewed. We'll contact you soon. "
               "You'll start receiving reports once you're approved.",
    "approved": "You're approved and will receive reports near you.",
    "rejected": "Your application wasn't approved.",
    "suspended": "Your account is suspended, so you won't receive reports for now.",
}

# Messages shown after a button press (?done=...).
RESULT_MESSAGES = {
    "accepted": ("ok", "You accepted the report. The reporter's number is below if they left one. "
                       "Remember to update your free spaces."),
    "taken": ("warn", "Another rescuer accepted this report a moment ago. Thank you for responding!"),
    "declined": ("ok", "Declined. We'll keep looking for someone else."),
    "flagged": ("ok", "Thanks. We've noted that this report looks fake."),
    "closed_false": ("ok", "Thanks. Enough rescuers flagged this report, so it has been closed as fake."),
    "handled": ("ok", "Marked as handled. Thank you for helping!"),
    "not_yours": ("warn", "That report is no longer waiting for your answer."),
    "bad_outcome": ("warn", "Please choose what happened before marking it handled."),
}


@router.post("/reports/{report_id}/{action}", dependencies=[Depends(verify_csrf)])
def respond(
    report_id: UUID,
    action: str,
    reason: str = Form(default=""),
    outcome: str = Form(default=""),
    user: CurrentUser = Depends(require_shelter_user),
    conn: Connection = Depends(get_conn),
    settings: Settings = Depends(get_settings),
):
    """Accept, decline, flag as fake, or mark handled."""
    if action == "accept":
        result = responses.accept(conn, user, report_id)
    elif action == "decline":
        result = responses.decline(conn, user, report_id, reason, settings)
    elif action == "false":
        result = responses.flag_false(conn, user, report_id, settings)
    elif action == "handled":
        result = responses.mark_handled(conn, user, report_id, outcome)
    else:
        raise HTTPException(404, "Unknown action.")
    anchor = "#accepted" if result == "accepted" else "#incoming"
    return RedirectResponse(f"/dashboard?done={result}{anchor}", status_code=303)


@router.get("", response_class=HTMLResponse)
def dashboard(
    request: Request,
    user: CurrentUser = Depends(require_shelter_user),
    conn: Connection = Depends(get_conn),
):
    shelter = conn.execute(
        text("""
            select id, name, org_type, status, review_note, species_accepted, service_radius_km,
                   capacity_total, capacity_available, capacity_updated_at
            from shelters where id = :id
        """),
        {"id": user.shelter_id},
    ).one()
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        {
            "user": user,
            "shelter": shelter,
            "status_message": STATUS_MESSAGES[shelter.status],
            "org_types": ORG_TYPES,
            "animal_types": ANIMAL_TYPES,
            "welcome": request.query_params.get("welcome") == "1",
            "reports": incoming_reports(conn, user.shelter_id),
            "accepted": accepted_reports(conn, user.shelter_id),
            "decline_reasons": responses.DECLINE_REASONS,
            "outcomes": responses.OUTCOMES,
            "message": RESULT_MESSAGES.get(request.query_params.get("done", "")),
        },
    )


@router.get("/reports/{report_id}/photo")
def report_photo(
    report_id: UUID,
    user: CurrentUser = Depends(require_shelter_user),
    conn: Connection = Depends(get_conn),
    settings: Settings = Depends(get_settings),
):
    """A report's photo, only for shelters alerted about it or that accepted it."""
    report = visible_report(conn, user.shelter_id, report_id)
    if report is None:
        raise HTTPException(404, "Photo not found.")
    jpeg = load_photo(conn, report.photo_path, settings.upload_dir)
    if jpeg is None:
        raise HTTPException(404, "Photo not found.")
    # "private": browsers may cache it, shared caches (proxies) must not.
    return Response(jpeg, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


def change_capacity(conn: Connection, user: CurrentUser, set_sql: str, params: dict):
    """Apply a capacity change, record it, and return the new numbers.

    `set_sql` is an SQL expression for the new free spaces (and maybe total),
    worked out inside the database so two quick taps can't overwrite each other.
    """
    row = conn.execute(
        text(f"""
            with old as (
                select capacity_available as available from shelters where id = :id for update
            )
            update shelters s
            set {set_sql}, capacity_updated_at = now()
            from old
            where s.id = :id
            returning old.available as old_available, s.capacity_available, s.capacity_total
        """),
        {"id": user.shelter_id, **params},
    ).one()

    if row.capacity_available != row.old_available:
        conn.execute(
            text("""
                insert into capacity_updates (shelter_id, old_value, new_value, changed_by)
                values (:shelter_id, :old, :new, :user_id)
            """),
            {"shelter_id": user.shelter_id, "old": row.old_available,
             "new": row.capacity_available, "user_id": user.id},
        )
    conn.execute(
        text("""
            insert into events (shelter_id, actor_type, actor_id, event_type, data)
            values (:shelter_id, 'shelter', :user_id, 'capacity_updated', cast(:data as jsonb))
        """),
        {"shelter_id": user.shelter_id, "user_id": str(user.id),
         "data": json.dumps({"old_available": row.old_available,
                             "available": row.capacity_available, "total": row.capacity_total})},
    )
    return row


def capacity_response(request: Request, row):
    """JSON for the page's instant +/- buttons; a normal redirect if JavaScript is off."""
    if "application/json" in request.headers.get("accept", ""):
        return JSONResponse({"available": row.capacity_available, "total": row.capacity_total})
    return RedirectResponse("/dashboard", status_code=303)


@router.post("/capacity", dependencies=[Depends(verify_csrf)])
def adjust_capacity(
    request: Request,
    change: int = Form(...),
    user: CurrentUser = Depends(require_shelter_user),
    conn: Connection = Depends(get_conn),
):
    """The − and + buttons: change free spaces by one, staying between 0 and the total."""
    if change not in (-1, 1):
        raise HTTPException(400, "Capacity can only change by one at a time.")
    row = change_capacity(
        conn, user,
        "capacity_available = greatest(0, least(s.capacity_total, old.available + :change))",
        {"change": change},
    )
    return capacity_response(request, row)


@router.post("/capacity/total", dependencies=[Depends(verify_csrf)])
def set_total(
    request: Request,
    total: int = Form(...),
    user: CurrentUser = Depends(require_shelter_user),
    conn: Connection = Depends(get_conn),
):
    """Change total spaces. Free spaces shrink too if they'd be more than the new total."""
    if not 0 <= total <= 10000:
        raise HTTPException(400, "Total spaces must be between 0 and 10,000.")
    row = change_capacity(
        conn, user,
        "capacity_total = :total, capacity_available = least(old.available, :total)",
        {"total": total},
    )
    return capacity_response(request, row)
