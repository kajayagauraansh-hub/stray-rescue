"""Public reporting flow: the form, saving a report, and the private status page."""

import json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import ValidationError
from sqlalchemy import Connection, text

from app.config import Settings, get_settings
from app.db import get_conn
from app.dispatch import dispatch
from app.phone_check import check_code
from app.responses import OUTCOMES
from app.photos import MAX_UPLOAD_BYTES, PhotoError, clean_photo, save_photo
from app.rate_limit import count_hit
from app.schemas import ANIMAL_TYPES, CONDITIONS, FLAGS, ReportIn, friendly_errors
from app.security import hash_token, new_tracking_token, private_hash
from app.templating import templates
from app.triage import save_score, score_report

router = APIRouter()
IST = ZoneInfo("Asia/Kolkata")

# What the reporter sees for each status, in plain words.
STATUS_TEXT = {
    "new": "Received. We are looking for a nearby rescuer.",
    "notified": "Nearby rescuers have been alerted.",
    "accepted": "A rescuer has accepted this case.",
    "handled": "This case has been handled. Thank you for reporting!",
    "false": "This report was closed by rescuers.",
    "expired": "We could not find a rescuer in time. Please also try local helplines.",
}


def status_text(row) -> str:
    if row.status == "accepted" and row.shelter_name:
        return f"{row.shelter_name} has accepted this case and is on the way."
    if row.status in ("new", "notified") and row.needs_admin:
        return ("We couldn't find a rescuer near this spot yet, so our team has been alerted "
                "to find help. If you can, please also call a local animal helpline.")
    if row.status == "notified" and row.alerted:
        return f"{row.alerted} nearby rescuer{'s have' if row.alerted != 1 else ' has'} been alerted."
    return STATUS_TEXT.get(row.status, row.status)

# The happy path a report moves along, shown as a tracker on the status page.
TRACKER_STEPS = [
    ("new", "Report received"),
    ("notified", "Nearby rescuers alerted"),
    ("accepted", "A rescuer accepted"),
    ("handled", "Animal helped"),
]


def tracker_steps(status: str) -> list[tuple[str, str]]:
    """Return (label, "done" | "current" | "todo") for each step.

    Reports closed as false or expired left the happy path, so they get no tracker.
    """
    order = [key for key, _ in TRACKER_STEPS]
    if status not in order:
        return []
    position = order.index(status)
    steps = []
    for i, (_, label) in enumerate(TRACKER_STEPS):
        if i < position or status == "handled":
            state = "done"
        elif i == position:
            state = "current"
        else:
            state = "todo"
        steps.append((label, state))
    return steps


def render_form(request: Request, settings: Settings, values: dict, errors: list[str],
                status_code: int = 200):
    return templates.TemplateResponse(
        request,
        "home.html",
        {
            "animal_types": ANIMAL_TYPES,
            "conditions": CONDITIONS,
            "flags": FLAGS,
            "values": values,
            "errors": errors,
            "phone_verification": settings.phone_verification,
        },
        status_code=status_code,
    )


@router.get("/", response_class=HTMLResponse)
def report_form(request: Request, settings: Settings = Depends(get_settings)):
    return render_form(request, settings, values={"flags": []}, errors=[])


@router.post("/report", response_class=HTMLResponse)
async def submit_report(
    request: Request,
    photo: UploadFile | None = File(default=None),
    animal_type: str = Form(default=""),
    condition: str = Form(default=""),
    description: str = Form(default=""),
    latitude: str = Form(default=""),
    longitude: str = Form(default=""),
    location_accuracy_m: str = Form(default=""),
    landmark: str = Form(default=""),
    phone: str = Form(default=""),
    phone_code: str = Form(default=""),
    flags: list[str] = Form(default=[]),
    website: str = Form(default=""),  # hidden "honeypot": people never fill it, bots often do
    conn: Connection = Depends(get_conn),
    settings: Settings = Depends(get_settings),
):
    # What the user typed, so we can refill the form if something is wrong.
    values = {
        "animal_type": animal_type, "condition": condition, "description": description,
        "latitude": latitude, "longitude": longitude,
        "location_accuracy_m": location_accuracy_m, "landmark": landmark, "phone": phone,
        "phone_code": phone_code, "flags": flags,
    }

    if website:
        return render_form(request, settings, values, ["Sorry, we could not accept this report."], 400)

    # 1. Check the text fields.
    errors: list[str] = []
    report: ReportIn | None = None
    try:
        report = ReportIn(
            **{k: v for k, v in values.items() if k not in ("flags", "phone_code")},
            flags={name: name in flags for name in FLAGS},
        )
    except ValidationError as exc:
        errors.extend(friendly_errors(exc))

    # 1b. Check the code texted to the phone, to make sure the number is real and theirs.
    # A wrong guess is still counted (returning normally commits it).
    if report is not None and settings.phone_verification and not check_code(conn, report.phone, phone_code):
        errors.append("The phone code is missing or not right. Tap \"Send code\", then type the "
                      "6-digit code from the text message.")

    # 2. Check and clean the photo (a photo is required, to discourage fake reports).
    jpeg: bytes | None = None
    try:
        data = await photo.read(MAX_UPLOAD_BYTES + 1) if photo else b""
        jpeg = clean_photo(data)
    except PhotoError as exc:
        errors.append(str(exc))

    if errors:
        return render_form(request, settings, values, errors, 422)

    # 3. Rate limits, per (hashed) IP address and per (hashed) phone number.
    ip_hash = private_hash("ip:" + (request.client.host if request.client else "unknown"))
    too_many = count_hit(conn, ip_hash, "hour") > settings.max_reports_per_ip_per_hour
    phone_hash = private_hash("phone:" + report.phone)
    too_many |= count_hit(conn, phone_hash, "day") > settings.max_reports_per_phone_per_day
    if too_many:
        # Returning normally still commits the counter increase; nothing else is saved.
        return render_form(
            request, settings, values,
            ["You have sent several reports recently. Please wait a while before sending another."],
            429,
        )

    # 4. Save the photo, then the report and an event, in one transaction.
    photo_name = save_photo(jpeg, settings.upload_dir)
    token = new_tracking_token()
    try:
        report_id = conn.execute(
            text("""
                insert into reports (
                    tracking_token_hash, animal_type, condition, description, flags,
                    photo_path, location, location_accuracy_m, area_label,
                    reporter_phone, reporter_ip_hash
                ) values (
                    :token_hash, :animal_type, :condition, :description, cast(:flags as jsonb),
                    :photo_path,
                    cast(extensions.st_setsrid(extensions.st_makepoint(:lng, :lat), 4326)
                         as extensions.geography),
                    :accuracy, :landmark, :phone, :ip_hash
                )
                returning id
            """),
            {
                "token_hash": hash_token(token),
                "animal_type": report.animal_type,
                "condition": report.condition,
                "description": report.description,
                "flags": json.dumps(report.flags),
                "photo_path": photo_name,
                "lng": report.longitude,
                "lat": report.latitude,
                "accuracy": report.location_accuracy_m,
                "landmark": report.landmark,
                "phone": report.phone,
                "ip_hash": ip_hash,
            },
        ).scalar_one()

        # Log what was reported (without the phone number) for later analysis.
        conn.execute(
            text("""
                insert into events (report_id, actor_type, event_type, data)
                values (:report_id, 'reporter', 'report_created', cast(:data as jsonb))
            """),
            {
                "report_id": report_id,
                "data": json.dumps({
                    "animal_type": report.animal_type,
                    "condition": report.condition,
                    "flags": report.flags,
                    "description_length": len(report.description),
                    "location_accuracy_m": report.location_accuracy_m,
                }),
            },
        )

        # Score how urgent it is (the reasons are saved with the score),
        # then alert nearby shelters. Their emails go out once this is saved.
        now = datetime.now(timezone.utc)
        save_score(conn, report_id, score_report(report.condition, report.flags, now, now))
        dispatch(conn, report_id, settings, now)
    except Exception:
        # The database save failed, so don't leave an orphan photo behind.
        (settings.upload_dir / photo_name).unlink(missing_ok=True)
        raise

    # Redirect so that refreshing the page doesn't send the report twice.
    return RedirectResponse(f"/status/{token}?new=1", status_code=303)


@router.get("/status/{token}", response_class=HTMLResponse)
def report_status(request: Request, token: str, new: int = 0, conn: Connection = Depends(get_conn)):
    row = conn.execute(
        text("""
            select r.animal_type, r.condition, r.area_label, r.status, r.created_at,
                   r.needs_admin, r.outcome, s.name as shelter_name,
                   (select count(*) from notifications n where n.report_id = r.id) as alerted
            from reports r
            left join shelters s on s.id = r.accepted_by_shelter_id
            where r.tracking_token_hash = :token_hash
        """),
        {"token_hash": hash_token(token)},
    ).one_or_none()

    if row is None:
        return templates.TemplateResponse(request, "not_found.html", status_code=404)

    return templates.TemplateResponse(
        request,
        "status.html",
        {
            "report": row,
            "animal_label": ANIMAL_TYPES.get(row.animal_type, row.animal_type),
            "condition_label": CONDITIONS.get(row.condition, row.condition),
            "status_text": status_text(row),
            "steps": tracker_steps(row.status),
            "outcome_label": OUTCOMES.get(row.outcome) if row.outcome else None,
            "reported_at": row.created_at.astimezone(IST).strftime("%d %b %Y, %I:%M %p IST"),
            "is_new": bool(new),
            "status_url": str(request.url).split("?")[0],
        },
    )
