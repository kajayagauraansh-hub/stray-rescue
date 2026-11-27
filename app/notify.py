"""Sending alert emails, using an "outbox".

Alerts are first saved as 'queued' rows in the notifications table, in the same
transaction as the report. A background job then sends them. So an email is
only ever sent for an alert that was really saved.

With no SMTP server configured, emails are printed to the server log instead
(marked 'logged'), which is handy while developing.
"""

import logging
import smtplib
from email.message import EmailMessage

from sqlalchemy import Connection, text

from app.config import Settings
from app.schemas import ANIMAL_TYPES, CONDITIONS
from app.triage import level_for

log = logging.getLogger("stray_rescue.email")


def distance_text(metres: float) -> str:
    return f"{round(metres / 10) * 10:.0f} m" if metres < 1000 else f"{metres / 1000:.1f} km"


def build_alert(row, settings: Settings) -> EmailMessage:
    """The alert email. It deliberately leaves out the exact location and the
    reporter's phone: the shelter logs in to see those."""
    animal = ANIMAL_TYPES.get(row.animal_type, row.animal_type)
    condition = CONDITIONS.get(row.condition, row.condition).lower()
    level = level_for(row.score_at_send)
    distance = distance_text(row.distance_m)

    msg = EmailMessage()
    msg["From"] = settings.email_from
    msg["To"] = row.email
    msg["Subject"] = f"[{level.upper()} {row.score_at_send}] {animal} · {condition} · {distance} from you"
    msg.set_content(
        f"Hello {row.shelter_name},\n\n"
        f"An animal near you needs help.\n\n"
        f"  Animal:    {animal} ({condition})\n"
        f"  Urgency:   {row.score_at_send}/100 ({level})\n"
        f"  Distance:  about {distance}\n"
        f"  Reported:  {row.description}\n\n"
        f"See the photo and exact location, and accept or decline, on your dashboard:\n"
        f"{settings.public_base_url}/dashboard\n\n"
        f"If nobody accepts soon, we'll alert rescuers further away.\n\n"
        f"Stray Rescue\n"
    )
    return msg


def send_email(msg: EmailMessage, settings: Settings) -> str:
    """Send one email. Returns the delivery status to record."""
    if not settings.smtp_host:
        log.warning("EMAIL (not sent, no SMTP configured)\nTo: %s\nSubject: %s\n\n%s",
                    msg["To"], msg["Subject"], msg.get_content())
        return "logged"
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as smtp:
        smtp.starttls()
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(msg)
    return "sent"


def send_queued(conn: Connection, settings: Settings, limit: int = 20) -> int:
    """Send queued alerts. Returns how many were processed."""
    rows = conn.execute(
        text("""
            select n.id, n.distance_m, n.score_at_send,
                   s.name as shelter_name, s.email,
                   r.animal_type, r.condition, r.description
            from notifications n
            join shelters s on s.id = n.shelter_id
            join reports r on r.id = n.report_id
            where n.delivery_status = 'queued'
            order by n.score_at_send desc, n.id
            for update of n skip locked
            limit :limit
        """),
        {"limit": limit},
    ).all()

    for row in rows:
        try:
            status = send_email(build_alert(row, settings), settings)
        except Exception:
            log.exception("Could not send alert email %s", row.id)
            status = "failed"
        conn.execute(
            text("update notifications set delivery_status = :status, sent_at = now() where id = :id"),
            {"status": status, "id": row.id},
        )
    return len(rows)


def send_test_email(to: str, settings: Settings) -> str:
    """Send one test email, to check the SMTP settings in .env work."""
    msg = EmailMessage()
    msg["From"] = settings.email_from
    msg["To"] = to
    msg["Subject"] = "Stray Rescue test email"
    msg.set_content("If you can read this, Stray Rescue can send alert emails.\n")
    return send_email(msg, settings)


if __name__ == "__main__":
    # Usage: python -m app.notify you@example.com
    import sys

    from app.config import get_settings

    logging.basicConfig(level=logging.INFO)
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m app.notify you@example.com")
    result = send_test_email(sys.argv[1], get_settings())
    print("Sent." if result == "sent" else "Not sent: SMTP_HOST is empty in .env, so it was only logged.")
