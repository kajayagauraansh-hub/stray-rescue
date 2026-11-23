"""Database connection.

We use SQLAlchemy "Core" with plain SQL (text()) rather than an ORM, so the
queries you read in the code are the queries Postgres runs.
"""

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Connection, Engine, create_engine

from app.config import get_settings


@lru_cache
def get_engine() -> Engine:
    # pool_pre_ping checks a pooled connection still works before using it.
    return create_engine(get_settings().sqlalchemy_url, pool_pre_ping=True)


def get_conn() -> Iterator[Connection]:
    """FastAPI dependency: one transaction per request.

    Everything a request writes is committed together at the end, or rolled
    back together if anything fails.
    """
    with get_engine().begin() as conn:
        yield conn
