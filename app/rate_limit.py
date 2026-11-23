"""Simple database-backed rate limiting.

Each (key, time window) pair has a counter. Every submission adds one; if the
counter goes over the limit, the submission is refused. Keys are hashed IPs or
hashed phone numbers, never the raw values.
"""

from typing import Literal

from sqlalchemy import Connection, text


def count_hit(conn: Connection, key: str, window: Literal["hour", "day"]) -> int:
    """Record one hit for `key` in the current hour/day and return the new count."""
    row = conn.execute(
        text("""
            insert into rate_limit_hits (key, window_start, count)
            values (:key, date_trunc(:window, now()), 1)
            on conflict (key, window_start)
            do update set count = rate_limit_hits.count + 1
            returning count
        """),
        {"key": key, "window": window},
    ).one()
    return row.count
