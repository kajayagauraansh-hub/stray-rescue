"""Logins for shelter staff and admins: passwords, sessions and CSRF protection.

- Passwords are hashed with Argon2, which is deliberately slow so stolen
  hashes are expensive to crack.
- After login, the user's id is kept in a signed session cookie. The
  signature (made with SECRET_KEY) means the browser can't edit it.
- Every logged-in form carries a CSRF token: a random value stored in the
  session that another website can't know, so it can't submit forms as you.
"""

import secrets
from dataclasses import dataclass
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Depends, HTTPException, Request
from sqlalchemy import Connection, text

from app.db import get_conn

_hasher = PasswordHasher()

# Used when an email isn't found, so a wrong email takes as long as a wrong
# password and attackers can't tell which emails have accounts.
_DUMMY_HASH = _hasher.hash("not-a-real-password")

MIN_PASSWORD_LENGTH = 10


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerificationError:
        return False


# ---------- Who is logged in ----------

@dataclass
class CurrentUser:
    id: UUID
    email: str
    role: str                 # "shelter" or "admin"
    shelter_id: UUID | None


class LoginRequired(Exception):
    """Raised when a page needs a login; main.py turns it into a redirect to /login."""


def log_in(request: Request, user_id: UUID) -> None:
    # Start a fresh session, so a session id planted before login is useless.
    request.session.clear()
    request.session["user_id"] = str(user_id)


def log_out(request: Request) -> None:
    request.session.clear()


def get_current_user(request: Request, conn: Connection = Depends(get_conn)) -> CurrentUser | None:
    user_id = request.session.get("user_id")
    if not user_id:
        return None
    # Look the user up on every request, so a deleted account stops working at once.
    row = conn.execute(
        text("select id, email, role, shelter_id from staff_users where id = :id"),
        {"id": user_id},
    ).one_or_none()
    if row is None:
        request.session.clear()
        return None
    return CurrentUser(id=row.id, email=row.email, role=row.role, shelter_id=row.shelter_id)


def require_user(user: CurrentUser | None = Depends(get_current_user)) -> CurrentUser:
    if user is None:
        raise LoginRequired()
    return user


def require_shelter_user(user: CurrentUser = Depends(require_user)) -> CurrentUser:
    if user.role != "shelter":
        raise HTTPException(status_code=403, detail="This page is for shelter accounts.")
    return user


def require_admin(user: CurrentUser = Depends(require_user)) -> CurrentUser:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="This page is for admins only.")
    return user


# ---------- CSRF ----------

def csrf_token(request: Request) -> str:
    """The session's CSRF token, created the first time it's needed."""
    token = request.session.get("csrf")
    if not token:
        token = secrets.token_urlsafe(24)
        request.session["csrf"] = token
    return token


async def csrf_ok(request: Request) -> bool:
    """True if the form's CSRF token matches the session's."""
    form = await request.form()
    sent = form.get("csrf_token") or request.headers.get("x-csrf-token", "")
    expected = request.session.get("csrf")
    return bool(expected) and secrets.compare_digest(str(sent), expected)


async def verify_csrf(request: Request) -> None:
    """Dependency for form posts: the form's token must match the session's."""
    if not await csrf_ok(request):
        raise HTTPException(
            status_code=403,
            detail="This form has expired. Please go back, refresh the page and try again.",
        )
