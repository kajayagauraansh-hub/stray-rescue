"""Finding rescuers for a report: who to alert, in what order, and when to widen the search.

How it works:
  1. Start at the first search radius (5 km by default).
  2. Alert every approved shelter in that radius that takes this animal and is
     willing to travel that far. Shelters with free space rank first, then nearer ones.
  3. If nobody fits, widen to the next radius straight away.
  4. If nobody accepts within `escalate_after_minutes` (or everyone alerted
     declines), widen to the next radius and alert the new shelters there.
  5. After the last radius, flag the report for an admin.
"""

import json
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import Connection, text

from app.config import Settings
from app.triage import save_score, score_report


def log_event(conn: Connection, report_id: UUID, event_type: str, data: dict,
              actor_type: str = "system", shelter_id: UUID | None = None, actor_id: str | None = None):
    conn.execute(
        text("""
            insert into events (report_id, shelter_id, actor_type, actor_id, event_type, data)
            values (:report_id, :shelter_id, :actor_type, :actor_id, :event_type, cast(:data as jsonb))
        """),
        {"report_id": report_id, "shelter_id": shelter_id, "actor_type": actor_type,
         "actor_id": actor_id, "event_type": event_type, "data": json.dumps(data)},
    )


def find_shelters(conn: Connection, report_id: UUID, radius_km: float):
    """Approved shelters within `radius_km` that take this animal, will travel this
    far, and haven't been alerted about this report yet. Best match first."""
    return conn.execute(
        text("""
            select s.id, s.capacity_available,
                   extensions.st_distance(s.location, r.location) as distance_m
            from shelters s
            join reports r on r.id = :report_id
            where s.status = 'approved'
              and r.animal_type = any(s.species_accepted)
              and extensions.st_dwithin(s.location, r.location, least(:radius_m, s.service_radius_km * 1000))
              and not exists (
                  select 1 from notifications n where n.report_id = r.id and n.shelter_id = s.id
              )
            order by (s.capacity_available > 0) desc,   -- shelters with free space first
                     distance_m asc                     -- then the nearest
        """),
        {"report_id": report_id, "radius_m": radius_km * 1000},
    ).all()


def dispatch(conn: Connection, report_id: UUID, settings: Settings, now: datetime,
             start_level: int = 0) -> int:
    """Alert shelters, starting at `start_level` and widening until someone fits.
    Returns how many shelters were alerted (0 means the report now needs an admin)."""
    report = conn.execute(
        text("select condition, flags, created_at, status from reports where id = :id"),
        {"id": report_id},
    ).one()
    triage = score_report(report.condition, report.flags, report.created_at, now, report.status)
    radii = settings.escalation_radii_km

    for level in range(start_level, len(radii)):
        radius = radii[level]
        shelters = find_shelters(conn, report_id, radius)
        if not shelters:
            log_event(conn, report_id, "no_shelters_in_radius", {"level": level, "radius_km": radius})
            continue

        for rank, shelter in enumerate(shelters, start=1):
            conn.execute(
                text("""
                    insert into notifications (report_id, shelter_id, escalation_level, radius_km,
                                               distance_m, rank, capacity_at_send, score_at_send)
                    values (:report_id, :shelter_id, :level, :radius, :distance, :rank, :capacity, :score)
                """),
                {"report_id": report_id, "shelter_id": shelter.id, "level": level, "radius": radius,
                 "distance": round(shelter.distance_m), "rank": rank,
                 "capacity": shelter.capacity_available, "score": triage.score},
            )
        conn.execute(
            text("""
                update reports
                set status = 'notified', escalation_level = :level, current_radius_km = :radius,
                    last_escalated_at = :now
                where id = :id
            """),
            {"id": report_id, "level": level, "radius": radius, "now": now},
        )
        log_event(conn, report_id, "shelters_notified", {
            "level": level, "radius_km": radius, "count": len(shelters), "score": triage.score,
            "shelters": [{"id": str(s.id), "distance_m": round(s.distance_m),
                          "capacity": s.capacity_available} for s in shelters],
        })
        return len(shelters)

    # Nobody anywhere in range: ask a human to help.
    conn.execute(
        text("""
            update reports
            set needs_admin = true, escalation_level = :level, current_radius_km = :radius,
                last_escalated_at = :now
            where id = :id
        """),
        {"id": report_id, "level": len(radii) - 1, "radius": radii[-1], "now": now},
    )
    log_event(conn, report_id, "needs_admin", {"radius_km": radii[-1], "score": triage.score})
    return 0


def escalate(conn: Connection, report_id: UUID, settings: Settings, now: datetime, why: str) -> int:
    """Widen the search for one open report by one radius. Also saves a fresh score,
    so the score history shows how urgency grew while the animal waited."""
    report = conn.execute(
        text("""
            select condition, flags, created_at, status, escalation_level, needs_admin
            from reports where id = :id for update
        """),
        {"id": report_id},
    ).one()
    if report.status not in ("new", "notified") or report.needs_admin:
        return 0

    save_score(conn, report_id, score_report(report.condition, report.flags, report.created_at, now, report.status))
    log_event(conn, report_id, "escalated", {"from_level": report.escalation_level, "why": why})
    return dispatch(conn, report_id, settings, now, start_level=report.escalation_level + 1)


def escalate_overdue(conn: Connection, settings: Settings, now: datetime) -> int:
    """Run by the background job: widen every report nobody has accepted in time.
    Returns how many reports were escalated or dispatched."""
    # Safety net: open reports that were never dispatched (e.g. sent before
    # alerting existed) get their first round of alerts now.
    never_sent = conn.execute(
        text("""
            select id from reports
            where status in ('new', 'notified') and not needs_admin and last_escalated_at is null
            order by created_at
            for update skip locked
            limit 50
        """)
    ).scalars().all()
    for report_id in never_sent:
        dispatch(conn, report_id, settings, now)

    cutoff = now - timedelta(minutes=settings.escalate_after_minutes)
    overdue = conn.execute(
        text("""
            select id from reports
            where status in ('new', 'notified') and not needs_admin
              and last_escalated_at < :cutoff
            order by created_at
            for update skip locked       -- if two job runs overlap, they skip each other's rows
            limit 50
        """),
        {"cutoff": cutoff},
    ).scalars().all()
    for report_id in overdue:
        escalate(conn, report_id, settings, now, why="no_one_accepted_in_time")
    return len(never_sent) + len(overdue)
