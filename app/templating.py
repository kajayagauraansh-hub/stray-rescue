"""The one Jinja2 template setup shared by every page."""

from fastapi.templating import Jinja2Templates

from app.auth import csrf_token
from app.config import PROJECT_ROOT

templates = Jinja2Templates(directory=PROJECT_ROOT / "app" / "templates")

# Lets any template write {{ csrf_token(request) }} inside a form.
templates.env.globals["csrf_token"] = csrf_token

# Added to CSS/JS links (?v=...) so browsers fetch fresh copies after the files
# change, instead of using an old cached version. Based on the newest file's time.
_static = PROJECT_ROOT / "app" / "static"
templates.env.globals["static_version"] = int(max(f.stat().st_mtime for f in _static.iterdir() if f.is_file()))
