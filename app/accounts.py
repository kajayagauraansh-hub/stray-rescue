"""Log in and log out, for shelter staff and admins."""

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import Connection, text

from app.auth import (
    _DUMMY_HASH, CurrentUser, csrf_ok, get_current_user, log_in, log_out, verify_csrf,
    verify_password,
)
from app.config import Settings, get_settings
from app.db import get_conn
from app.rate_limit import count_hit
from app.security import private_hash
from app.templating import templates

router = APIRouter()


def home_for(role: str) -> str:
    return "/admin" if role == "admin" else "/dashboard"


def render_login(request: Request, user: CurrentUser | None, email: str = "",
                 error: str | None = None, status_code: int = 200):
    return templates.TemplateResponse(
        request,
        "login.html",
        {
            "email": email,
            "error": error,
            # Already logged in? Say so, but still show the form so you can switch
            # accounts (e.g. from a shelter account to an admin one).
            "current_user": user,
            "current_home": home_for(user.role) if user else None,
        },
        status_code=status_code,
    )


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, user: CurrentUser | None = Depends(get_current_user)):
    return render_login(request, user)


@router.post("/login", response_class=HTMLResponse)
async def login(
    request: Request,
    email: str = Form(default=""),
    password: str = Form(default=""),
    user: CurrentUser | None = Depends(get_current_user),
    conn: Connection = Depends(get_conn),
    settings: Settings = Depends(get_settings),
):
    def fail(message: str, status: int):
        return render_login(request, user, email, message, status)

    # The login page may have been open while you logged in or out in another tab,
    # which replaces the form's security token. Show the form again rather than an error page.
    if not await csrf_ok(request):
        return fail("Your session changed in another tab. Please enter your details again.", 400)

    # Slow down password guessing: a limited number of attempts per IP per hour.
    ip_hash = private_hash("login-ip:" + (request.client.host if request.client else "unknown"))
    if count_hit(conn, ip_hash, "hour") > settings.max_login_attempts_per_ip_per_hour:
        return fail("Too many login attempts. Please wait an hour and try again.", 429)

    row = conn.execute(
        text("select id, password_hash, role from staff_users where lower(email) = lower(:email)"),
        {"email": email.strip()},
    ).one_or_none()

    # Always check a hash (a dummy one if the email is unknown), so both cases take equal time.
    ok = verify_password(row.password_hash if row else _DUMMY_HASH, password)
    if not (row and ok):
        return fail("That email and password don't match. Please try again.", 401)

    conn.execute(text("update staff_users set last_login_at = now() where id = :id"), {"id": row.id})
    log_in(request, row.id)   # replaces any account that was logged in before
    return RedirectResponse(home_for(row.role), status_code=303)


@router.post("/logout", dependencies=[Depends(verify_csrf)])
def logout(request: Request):
    log_out(request)
    return RedirectResponse("/", status_code=303)
