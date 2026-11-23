"""Entry point: creates the FastAPI app and plugs in the routes.

Run locally with:  .venv/bin/uvicorn app.main:app --reload
"""

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.config import PROJECT_ROOT
from app.reports import router as reports_router

app = FastAPI(title="Stray Rescue")

# CSS and JavaScript. Uploaded photos are deliberately NOT served publicly.
app.mount("/static", StaticFiles(directory=PROJECT_ROOT / "app" / "static"), name="static")

app.include_router(reports_router)
