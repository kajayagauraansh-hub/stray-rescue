"""Private demo mode: only people who have the secret link can open the site.

Set ACCESS_KEY to turn it on. The link to share is  https://<site>/?key=<ACCESS_KEY>
Opening it once stores a pass in a cookie (valid 90 days), and the key is removed
from the address bar, so the visitor can then browse normally. Anyone without the
pass gets a short "private demo" page. With ACCESS_KEY empty (local development),
the site is open as usual.

The pass is a separate cookie, not part of the login session, so logging in or out
doesn't lose it.
"""

import hmac

from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import get_settings
from app.security import private_hash

ACCESS_COOKIE = "sr_access"
PASS_DAYS = 90
# Always open: styles and scripts, and the health check the host uses.
OPEN_PREFIXES = ("/static/", "/healthz")

PRIVATE_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>Private demo · Stray Rescue</title>
<style>
  body { margin: 0; min-height: 100vh; display: grid; place-items: center; padding: 24px;
         background: #160c33; color: #fff8ee; font: 18px/1.5 system-ui, sans-serif; }
  main { max-width: 440px; text-align: center; }
  h1 { font-size: 28px; margin: 0 0 12px; }
  p { color: #cfc4ea; margin: 0 0 12px; }
</style></head>
<body><main>
  <h1>&#128062; This is a private demo</h1>
  <p>Stray Rescue is still being tested, so it's only open to people with the invite link.</p>
  <p>If you were sent a link, please open that exact link again.</p>
  <p>For an animal that needs help right now, please call a local animal helpline.</p>
</main></body></html>"""


def _pass_value(key: str) -> str:
    return private_hash("access-pass:" + key)


def _same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


class AccessGate(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        settings = get_settings()
        key = settings.access_key
        if not key or request.url.path.startswith(OPEN_PREFIXES):
            return await call_next(request)

        # 1. Opened with the secret link: hand out the pass, then reload without the key.
        # In a web address "+" means a space, so a generated key like "ab+cd=" arrives as
        # "ab cd=" unless it was encoded. Keys never contain spaces, so turn them back.
        given = request.query_params.get("key")
        if given is not None and _same(given.replace(" ", "+"), key):
            clean = request.url.remove_query_params("key")
            target = clean.path + (f"?{clean.query}" if clean.query else "")
            response = RedirectResponse(target, status_code=303)
            response.set_cookie(
                ACCESS_COOKIE, _pass_value(key), max_age=PASS_DAYS * 24 * 3600,
                httponly=True, secure=settings.cookie_secure, samesite="lax",
            )
            return response

        # 2. Has a valid pass: carry on, but ask search engines not to list anything.
        if _same(request.cookies.get(ACCESS_COOKIE, ""), _pass_value(key)):
            response = await call_next(request)
            response.headers["X-Robots-Tag"] = "noindex, nofollow"
            return response

        # 3. No pass.
        return HTMLResponse(PRIVATE_PAGE, status_code=403, headers={"X-Robots-Tag": "noindex, nofollow"})
