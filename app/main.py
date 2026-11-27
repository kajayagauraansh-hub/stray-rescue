"""Entry point: creates the FastAPI app and plugs in the routes.

Run locally with:  .venv/bin/uvicorn app.main:app --reload
"""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from starlette.middleware.sessions import SessionMiddleware

from app.accounts import router as accounts_router
from app.admin import router as admin_router
from app.auth import LoginRequired
from app.config import PROJECT_ROOT, get_settings
from app.dashboard import router as dashboard_router
from app.reports import router as reports_router
from app.shelters import router as shelters_router
from app.templating import templates

app = FastAPI(title="Stray Rescue")

# Signed session cookie for shelter and admin logins.
settings = get_settings()
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    session_cookie="sr_session",
    max_age=7 * 24 * 3600,        # stay logged in for a week
    same_site="lax",              # not sent with form posts from other websites
    https_only=settings.cookie_secure,
)

# CSS and JavaScript. Uploaded photos are deliberately NOT served publicly.
app.mount("/static", StaticFiles(directory=PROJECT_ROOT / "app" / "static"), name="static")

app.include_router(reports_router)
app.include_router(accounts_router)
app.include_router(shelters_router)
app.include_router(dashboard_router)
app.include_router(admin_router)


@app.exception_handler(LoginRequired)
async def login_required_handler(request: Request, exc: LoginRequired):
    return RedirectResponse("/login", status_code=303)


@app.exception_handler(HTTPException)
async def http_error_handler(request: Request, exc: HTTPException):
    """Friendly HTML error pages for people; JSON for the page's own fetch() calls."""
    if "application/json" in request.headers.get("accept", ""):
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
    return templates.TemplateResponse(
        request, "error.html", {"status": exc.status_code, "message": exc.detail},
        status_code=exc.status_code,
    )
