"""The one Jinja2 template setup shared by every page."""

from fastapi.templating import Jinja2Templates

from app.auth import csrf_token
from app.config import PROJECT_ROOT

templates = Jinja2Templates(directory=PROJECT_ROOT / "app" / "templates")

# Lets any template write {{ csrf_token(request) }} inside a form.
templates.env.globals["csrf_token"] = csrf_token
