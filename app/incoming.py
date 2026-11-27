"""Which open reports an approved shelter can see, scored and sorted by urgency.

This one query decides what a shelter may see (the list, the exact location,
the photo), so the rules live in a single place:
  - the shelter is approved,
  - nobody has accepted the report yet,
  - the shelter takes that kind of animal,
  - the animal is within the shelter's travel distance.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import Connection, text

from app.schemas import ANIMAL_TYPES, CONDITIONS
from app.triage import TriageResult, format_minutes, score_report


@dataclass
class IncomingReport:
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

    @property
    def distance_text(self) -> str:
        if self.distance_m < 1000:
            return f"{round(self.distance_m / 10) * 10:.0f} m away"
        return f"{self.distance_m / 1000:.1f} km away"

    @property
    def waiting_text(self) -> str:
        return "just now" if self.minutes_waiting < 1 else f"{format_minutes(self.minutes_waiting)} ago"


def nearby_reports(conn: Connection, shelter_id: UUID, report_id: UUID | None = None,
                   limit: int = 50) -> list[IncomingReport]:
    """Open reports this shelter may see, most urgent first (then nearest)."""
    rows = conn.execute(
        text(f"""
            select r.id, r.animal_type, r.condition, r.flags, r.description, r.area_label,
                   r.photo_path, r.status, r.created_at,
                   extensions.st_y(r.location::extensions.geometry) as lat,
                   extensions.st_x(r.location::extensions.geometry) as lng,
                   extensions.st_distance(r.location, s.location) as distance_m
            from reports r
            join shelters s on s.id = :shelter_id
            where s.status = 'approved'
              and r.status in ('new', 'notified')
              and r.animal_type = any(s.species_accepted)
              and extensions.st_dwithin(r.location, s.location, s.service_radius_km * 1000)
              {"and r.id = :report_id" if report_id else ""}
            order by r.created_at desc
            limit :limit
        """),
        {"shelter_id": shelter_id, "report_id": report_id, "limit": limit},
    ).all()

    now = datetime.now(timezone.utc)
    reports = [
        IncomingReport(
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
        )
        for row in rows
    ]
    reports.sort(key=lambda r: (-r.triage.score, r.distance_m))
    return reports
