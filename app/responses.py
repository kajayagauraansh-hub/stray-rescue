"""What a shelter can do with a report it was alerted about.

Each function returns a short result word that the dashboard turns into a
message, e.g. "accepted" or "taken" (someone else got there first).
"""

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import Connection, text

from app.auth import CurrentUser
from app.config import Settings
from app.dispatch import escalate, log_event

DECLINE_REASONS = {
    "no_space": "No space right now",
    "too_far": "Too far for us",
    "cant_handle": "We can't handle this animal or condition",
    "no_one_free": "Nobody free to go right now",
    "other": "Other reason",
}

OUTCOMES = {
    "treated_released": "Treated and released back to its area",
    "taken_in": "Taken into care",
    "referred": "Handed to a vet or another rescuer",
    "not_found": "Couldn't find the animal",
    "died": "Sadly, the animal died",
}


def _pending_alert(conn: Connection, report_id: UUID, shelter_id: UUID):
    """This shelter's unanswered alert for the report (locked while we respond), or None.
    Suspended shelters can't respond, even to alerts they got before suspension."""
    return conn.execute(
        text("""
            select n.id, n.rank, n.distance_m, n.escalation_level
            from notifications n
            join shelters s on s.id = n.shelter_id
            where n.report_id = :report_id and n.shelter_id = :shelter_id
              and n.response = 'pending' and s.status = 'approved'
            for update of n
        """),
        {"report_id": report_id, "shelter_id": shelter_id},
    ).one_or_none()


def _respond(conn: Connection, alert_id: int, response: str, reason: str | None = None):
    conn.execute(
        text("""
            update notifications set response = :response, decline_reason = :reason, responded_at = now()
            where id = :id
        """),
        {"id": alert_id, "response": response, "reason": reason},
    )


def _close_other_alerts(conn: Connection, report_id: UUID):
    conn.execute(
        text("""
            update notifications set response = 'superseded', responded_at = now()
            where report_id = :report_id and response = 'pending'
        """),
        {"report_id": report_id},
    )


def _escalate_if_nobody_left(conn: Connection, report_id: UUID, settings: Settings) -> None:
    """If every alerted shelter has said no, search wider now instead of waiting."""
    still_waiting = conn.execute(
        text("select 1 from notifications where report_id = :id and response = 'pending' limit 1"),
        {"id": report_id},
    ).first()
    if not still_waiting:
        escalate(conn, report_id, settings, datetime.now(timezone.utc), why="all_alerted_shelters_said_no")


def accept(conn: Connection, user: CurrentUser, report_id: UUID) -> str:
    alert = _pending_alert(conn, report_id, user.shelter_id)
    if alert is None:
        return "not_yours"

    # Only one shelter can win: the update only matches while the report is still open.
    won = conn.execute(
        text("""
            update reports
            set status = 'accepted', accepted_by_shelter_id = :shelter_id, accepted_at = now(),
                needs_admin = false
            where id = :id and status in ('new', 'notified')
            returning created_at
        """),
        {"id": report_id, "shelter_id": user.shelter_id},
    ).one_or_none()
    if won is None:
        return "taken"

    _respond(conn, alert.id, "accepted")
    _close_other_alerts(conn, report_id)
    minutes = (datetime.now(timezone.utc) - won.created_at).total_seconds() / 60
    log_event(conn, report_id, "report_accepted",
              {"rank": alert.rank, "distance_m": alert.distance_m,
               "escalation_level": alert.escalation_level, "minutes_to_accept": round(minutes, 1)},
              actor_type="shelter", shelter_id=user.shelter_id, actor_id=str(user.id))
    return "accepted"


def decline(conn: Connection, user: CurrentUser, report_id: UUID, reason: str, settings: Settings) -> str:
    if reason not in DECLINE_REASONS:
        reason = "other"
    alert = _pending_alert(conn, report_id, user.shelter_id)
    if alert is None:
        return "not_yours"

    _respond(conn, alert.id, "declined", reason)
    log_event(conn, report_id, "report_declined", {"reason": reason, "rank": alert.rank},
              actor_type="shelter", shelter_id=user.shelter_id, actor_id=str(user.id))
    _escalate_if_nobody_left(conn, report_id, settings)
    return "declined"


def flag_false(conn: Connection, user: CurrentUser, report_id: UUID, settings: Settings) -> str:
    """One shelter's flag only hides the report from that shelter. It is closed as
    false once enough different shelters agree, so one mistake can't bury a real case."""
    alert = _pending_alert(conn, report_id, user.shelter_id)
    if alert is None:
        return "not_yours"

    _respond(conn, alert.id, "false_report")
    log_event(conn, report_id, "report_flagged_false", {"rank": alert.rank},
              actor_type="shelter", shelter_id=user.shelter_id, actor_id=str(user.id))

    flags = conn.execute(
        text("select count(*) from notifications where report_id = :id and response = 'false_report'"),
        {"id": report_id},
    ).scalar_one()
    if flags >= settings.false_report_threshold:
        closed = conn.execute(
            text("""
                update reports set status = 'false', needs_admin = false
                where id = :id and status in ('new', 'notified') returning id
            """),
            {"id": report_id},
        ).first()
        if closed:
            _close_other_alerts(conn, report_id)
            log_event(conn, report_id, "report_closed_as_false", {"flags": flags})
            return "closed_false"
    else:
        _escalate_if_nobody_left(conn, report_id, settings)
    return "flagged"


def mark_handled(conn: Connection, user: CurrentUser, report_id: UUID, outcome: str) -> str:
    if outcome not in OUTCOMES:
        return "bad_outcome"
    done = conn.execute(
        text("""
            update reports set status = 'handled', handled_at = now(), outcome = :outcome
            where id = :id and accepted_by_shelter_id = :shelter_id and status = 'accepted'
            returning id
        """),
        {"id": report_id, "shelter_id": user.shelter_id, "outcome": outcome},
    ).first()
    if done is None:
        return "not_yours"
    log_event(conn, report_id, "report_handled", {"outcome": outcome},
              actor_type="shelter", shelter_id=user.shelter_id, actor_id=str(user.id))
    return "handled"
