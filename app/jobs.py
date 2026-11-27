"""Background jobs: send queued alert emails and escalate reports nobody accepted.

They run every few seconds inside the web server. They can also be run once
from the terminal (for example from a cron job in production):

    .venv/bin/python -m app.jobs
"""

import asyncio
import logging
from datetime import datetime, timezone

from fastapi.concurrency import run_in_threadpool
from sqlalchemy import text

from app.config import Settings, get_settings
from app.db import get_engine
from app.dispatch import escalate_overdue
from app.notify import send_queued

log = logging.getLogger("stray_rescue.jobs")

# Any fixed number works; it just has to be the same for every copy of the app.
ESCALATION_LOCK_ID = 727301


def run_once(settings: Settings) -> None:
    engine = get_engine()

    # Escalation runs in one process at a time: a Postgres "advisory lock" makes
    # a second copy of the app skip this step instead of escalating twice.
    with engine.begin() as conn:
        if conn.execute(text("select pg_try_advisory_xact_lock(:id)"), {"id": ESCALATION_LOCK_ID}).scalar():
            escalated = escalate_overdue(conn, settings, datetime.now(timezone.utc))
            if escalated:
                log.info("Escalated %d report(s)", escalated)

    # Emails are sent after the escalation above is saved, in their own transaction.
    with engine.begin() as conn:
        send_queued(conn, settings)


async def run_forever() -> None:
    settings = get_settings()
    while True:
        try:
            await run_in_threadpool(run_once, settings)   # the database calls block, so use a thread
        except Exception:
            log.exception("Background job failed; will retry")
        await asyncio.sleep(settings.jobs_interval_seconds)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run_once(get_settings())
