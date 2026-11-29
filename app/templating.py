"""The one Jinja2 template setup shared by every page."""

from fastapi.templating import Jinja2Templates

from app.auth import csrf_token
from app.config import PROJECT_ROOT, get_settings

templates = Jinja2Templates(directory=PROJECT_ROOT / "app" / "templates")

# Lets any template write {{ csrf_token(request) }} inside a form.
templates.env.globals["csrf_token"] = csrf_token

# Added to CSS/JS links (?v=...) so browsers fetch fresh copies after the files
# change, instead of using an old cached version. Based on the newest file's time,
# checked on each page load (only a handful of files) so it's right even when the
# server wasn't restarted after a CSS/JS change.
_STATIC = PROJECT_ROOT / "app" / "static"


def static_version() -> int:
    return int(max(f.stat().st_mtime for f in _STATIC.iterdir() if f.is_file()))


templates.env.globals["static_version"] = static_version

# Pages show a "private demo" banner while the site is invite-only (ACCESS_KEY set).
templates.env.globals["demo_mode"] = lambda: bool(get_settings().access_key)
