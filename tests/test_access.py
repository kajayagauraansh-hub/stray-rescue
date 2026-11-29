"""Private demo mode: the site only opens for people with the secret link."""

import pytest
from fastapi.testclient import TestClient

from app import access, templating
from app.config import Settings, get_settings
from app.main import app

KEY = "test-secret-link-key"


@pytest.fixture
def gated(monkeypatch):
    settings = Settings(access_key=KEY)
    monkeypatch.setattr(access, "get_settings", lambda: settings)
    monkeypatch.setattr(templating, "get_settings", lambda: settings)
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def test_without_the_link_you_see_the_private_page(gated):
    resp = gated.get("/")
    assert resp.status_code == 403 and "private demo" in resp.text
    assert resp.headers["x-robots-tag"] == "noindex, nofollow"
    assert gated.get("/login").status_code == 403
    assert gated.get("/", params={"key": "wrong"}).status_code == 403


def test_the_link_gives_a_pass_and_hides_the_key(gated):
    resp = gated.get("/", params={"key": KEY}, follow_redirects=False)
    assert resp.status_code == 303 and resp.headers["location"] == "/"
    assert KEY not in resp.headers["set-cookie"]          # the cookie holds a hash, not the key

    page = gated.get("/")
    assert page.status_code == 200 and "Private demo" in page.text   # banner on every page
    assert page.headers["x-robots-tag"] == "noindex, nofollow"


def test_key_is_removed_but_other_parts_of_the_address_stay(gated):
    resp = gated.get("/login", params={"key": KEY, "next": "x"}, follow_redirects=False)
    assert resp.headers["location"] == "/login?next=x"


def test_key_with_plus_sign_works_typed_or_encoded(monkeypatch):
    settings = Settings(access_key="ab+cd/ef=")
    monkeypatch.setattr(access, "get_settings", lambda: settings)
    with TestClient(app) as c:
        for raw in ("ab+cd/ef=", "ab%2Bcd%2Fef%3D"):       # as typed, and properly encoded
            resp = c.get(f"/?key={raw}", follow_redirects=False)
            assert resp.status_code == 303, raw


def test_styles_and_health_check_stay_open(gated):
    assert gated.get("/healthz").json() == {"ok": True}
    assert gated.get("/static/style.css").status_code == 200


def test_without_an_access_key_the_site_is_open():
    with TestClient(app) as c:
        resp = c.get("/healthz")
        assert resp.status_code == 200 and "x-robots-tag" not in resp.headers
