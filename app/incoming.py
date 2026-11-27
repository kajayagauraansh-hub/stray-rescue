"""Which reports a shelter can see on its dashboard.

These queries decide what a shelter may see (the list, the exact location,
the photo, the reporter's phone), so the rules live in one place:
  - Incoming: reports the shelter was alerted about, hasn't answered, and
    nobody has accepted yet. Only while the shelter is approved.
  - Accepted: reports this shelter accepted. Only these show the reporter's phone.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import Connection, text

from app.schemas import ANIMAL_TYPES, CONDITIONS
from app.triage import TriageResult, format_minutes, score_report

_COLUMNS = """
    r.id, r.animal_type, r.condition, r.flags, r.description, r.area_label, r.photo_path,
    r.status, r.created_at, r.accepted_at, r.reporter_phone,
    extensions.st_y(r.location::extensions.geometry) as lat,
    extensions.st_x(r.location::extensions.geometry) as lng,
    extensions.st_distance(r.location, s.location) as distance_m
"""


@dataclass
class ShelterReport:
    id: UUID
    animal_label: str
    condition_label: str
    description: str
    landmark: str | None
    photo_path: str
    lat: float
    lng: float
    distance_m: float
    minutes_waiting: float
    triage: TriageResult
    reporter_phone: str | None = None     # only filled in for reports this shelter accepted

    @property
    def distance_text(self) -> str:
        if self.distance_m < 1000:
            return f"{round(self.distance_m / 10) * 10:.0f} m away"
        return f"{self.distance_m / 1000:.1f} km away"

    @property
    def waiting_text(self) -> str:
        return "just now" if self.minutes_waiting < 1 else f"{format_minutes(self.minutes_waiting)} ago"

    @property
    def whatsapp_number(self) -> str | None:
        return self.reporter_phone.lstrip("+") if self.reporter_phone else None


def _build(rows, include_phone: bool) -> list[ShelterReport]:
    now = datetime.now(timezone.utc)
    return [
        ShelterReport(
            id=row.id,
            animal_label=ANIMAL_TYPES.get(row.animal_type, row.animal_type),
            condition_label=CONDITIONS.get(row.condition, row.condition),
            description=row.description,
            landmark=row.area_label,
            photo_path=row.photo_path,
            lat=row.lat,
            lng=row.lng,
            distance_m=row.distance_m,
            minutes_waiting=(now - row.created_at).total_seconds() / 60,
            # Scored live, so the "waiting" points are always up to date.
            triage=score_report(row.condition, row.flags, row.created_at, now, row.status),
            reporter_phone=row.reporter_phone if include_phone else None,
        )
        for row in rows
    ]


def incoming_reports(conn: Connection, shelter_id: UUID, report_id: UUID | None = None) -> list[ShelterReport]:
    """Reports waiting for this shelter's answer, most urgent first (then nearest)."""
    rows = conn.execute(
        text(f"""
            select {_COLUMNS}
            from notifications n
            join reports r on r.id = n.report_id
            join shelters s on s.id = n.shelter_id
            where n.shelter_id = :shelter_id
              and n.response = 'pending'
              and s.status = 'approved'
              and r.status in ('new', 'notified')
              {"and r.id = :report_id" if report_id else ""}
            limit 100
        """),
        {"shelter_id": shelter_id, "report_id": report_id},
    ).all()
    reports = _build(rows, include_phone=False)
    reports.sort(key=lambda r: (-r.triage.score, r.distance_m))
    return reports


def accepted_reports(conn: Connection, shelter_id: UUID, report_id: UUID | None = None) -> list[ShelterReport]:
    """Reports this shelter accepted and hasn't marked handled yet, oldest first."""
    rows = conn.execute(
        text(f"""
            select {_COLUMNS}
            from reports r
            join shelters s on s.id = r.accepted_by_shelter_id
            where r.accepted_by_shelter_id = :shelter_id
              and r.status = 'accepted'
              {"and r.id = :report_id" if report_id else ""}
            order by r.accepted_at
            limit 100
        """),
        {"shelter_id": shelter_id, "report_id": report_id},
    ).all()
    return _build(rows, include_phone=True)


def visible_report(conn: Connection, shelter_id: UUID, report_id: UUID) -> ShelterReport | None:
    """The report if this shelter may see it right now (used for photos)."""
    found = incoming_reports(conn, shelter_id, report_id) or accepted_reports(conn, shelter_id, report_id)
    return found[0] if found else None
