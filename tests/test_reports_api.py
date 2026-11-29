"""End-to-end tests of the reporting flow against the real database (rolled back)."""

import re

from sqlalchemy import text

from app.config import PROJECT_ROOT

from tests.conftest import make_jpeg

FORM = {
    "animal_type": "dog",
    "condition": "injured",
    "description": "Brown dog limping, wound on back leg",
    # In the Bay of Bengal, so no real shelter is ever alerted by these tests.
    "latitude": "15.500000",
    "longitude": "88.500000",
    "location_accuracy_m": "12",
    "landmark": "Behind the bus stop",
    "phone": "98765 43210",
    "flags": ["bleeding", "cant_walk"],
}


def submit(client, form=FORM, photo=True):
    files = {"photo": ("dog.jpg", make_jpeg(), "image/jpeg")} if photo else {}
    return client.post("/report", data=form, files=files, follow_redirects=False)


def count_reports(db_conn) -> int:
    return db_conn.execute(text("select count(*) from reports")).scalar_one()


def test_valid_report_is_saved_and_trackable(client, db_conn):
    before = count_reports(db_conn)
    resp = submit(client)

    assert resp.status_code == 303
    status_path = resp.headers["location"].split("?")[0]
    assert status_path.startswith("/status/")
    assert count_reports(db_conn) == before + 1

    row = db_conn.execute(text("""
        select r.id, r.animal_type, r.condition, r.flags, r.reporter_phone, r.photo_path,
               r.status, r.area_label,
               extensions.st_y(r.location::extensions.geometry) as lat,
               extensions.st_x(r.location::extensions.geometry) as lng
        from reports r order by created_at desc limit 1
    """)).one()
    assert row.condition == "injured"
    assert row.flags["bleeding"] is True and row.flags["hit_by_vehicle"] is False
    assert row.reporter_phone == "+919876543210"
    assert row.status == "new"
    assert abs(row.lat - 15.5) < 1e-6 and abs(row.lng - 88.5) < 1e-6
    saved = db_conn.execute(text("select data from photos where name = :name"), {"name": row.photo_path}).scalar_one()
    assert bytes(saved[:2]) == b"\xff\xd8"           # the photo is stored, as a JPEG

    # An event was logged, and it does not contain the phone number.
    events = db_conn.execute(
        text("select event_type, data from events where report_id = :id order by id"), {"id": row.id}
    ).all()
    types = [e.event_type for e in events]
    assert types[:2] == ["report_created", "report_scored"]
    assert types[-1] == "needs_admin"          # no shelters out at sea, so an admin is alerted
    assert "9876543210" not in str([e.data for e in events])

    # It was scored, with reasons: injured 40 + bleeding 20 + can't walk 20 = 80, critical.
    score = db_conn.execute(
        text("select score, level, reasons, rules_version from triage_scores where report_id = :id"),
        {"id": row.id},
    ).one()
    assert (score.score, score.level, score.rules_version) == (80, "critical", "v1")
    assert [r["label"] for r in score.reasons] == ["Injured", "Bleeding", "Can't stand or walk"]

    # The status page works and doesn't reveal the phone number.
    page = client.get(status_path)
    assert page.status_code == 200
    assert "our team has been alerted" in page.text     # nobody nearby, so the reporter is told
    assert "9876543210" not in page.text


def test_report_without_photo_is_rejected(client, db_conn):
    before = count_reports(db_conn)
    resp = submit(client, photo=False)
    assert resp.status_code == 422
    assert "Please add a photo" in resp.text
    assert count_reports(db_conn) == before


def test_report_without_location_is_rejected(client, db_conn):
    resp = submit(client, form={**FORM, "latitude": "", "longitude": ""})
    assert resp.status_code == 422
    assert "location on the map" in resp.text


def test_honeypot_blocks_bots(client, db_conn):
    before = count_reports(db_conn)
    resp = submit(client, form={**FORM, "website": "http://spam.example"})
    assert resp.status_code == 400
    assert count_reports(db_conn) == before


def test_rate_limit_per_ip(client, db_conn):
    # The test settings allow 3 reports per hour from one IP (and 5 per phone per day).
    for _ in range(3):
        assert submit(client).status_code == 303
    resp = submit(client)
    assert resp.status_code == 429
    assert "several reports recently" in resp.text


def test_unknown_status_link_shows_not_found(client):
    assert client.get("/status/not-a-real-token").status_code == 404


def test_report_without_phone_is_rejected(client, db_conn):
    before = count_reports(db_conn)
    resp = submit(client, form={**FORM, "phone": ""})
    assert resp.status_code == 422
    assert "Please enter your 10-digit mobile number" in resp.text
    assert count_reports(db_conn) == before


def test_photo_can_come_from_gallery_or_camera(client):
    page = client.get("/").text
    gallery = re.search(r'<input type="file" name="photo"[^>]*>', page).group(0)
    camera = re.search(r'<input type="file" id="photo-camera"[^>]*>', page).group(0)
    assert "capture" not in gallery          # the main box lets people pick from the gallery
    assert 'capture="environment"' in camera  # the button opens the camera directly
    assert "name=" not in camera              # its photo is copied into the main field


def test_language_picker_loads_nothing_from_google_by_default(client):
    page = client.get("/").text
    assert 'class="lang-select"' in page and "हिन्दी" in page
    assert "translate.google.com" not in page   # only loaded by translate.js after someone picks a language


def test_css_and_js_links_carry_a_version(client):
    """So browsers fetch fresh copies after an update instead of stale cached ones."""
    page = client.get("/").text
    links = re.findall(r'/static/[\w.-]+\.(?:css|js)(\?v=\d+)?"', page)
    assert links and all(version for version in links)


def test_every_marked_line_has_a_hand_written_hindi_version(client):
    """Lines marked data-i18n (legal notice, triage options...) must all be in phrases.js."""
    keys = set(re.findall(r'data-i18n="([^"]+)"', client.get("/").text))
    source = (PROJECT_ROOT / "app" / "static" / "phrases.js").read_text()
    hindi = set(re.findall(r'^\s*"([a-z_.]+)":', source, re.M))
    assert keys and keys <= hindi, f"missing Hindi for: {sorted(keys - hindi)}"
