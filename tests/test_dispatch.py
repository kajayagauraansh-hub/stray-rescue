"""Alerting shelters, responding, escalation and the email outbox (real database, rolled back).

Everything happens in the Bay of Bengal so no real shelter or report is involved.
Distances from the report at (15.0, 88.0): 0.01° of latitude is about 1.1 km.
"""

import logging
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from app.auth import hash_password
from app.config import Settings
from app.dispatch import escalate_overdue
from app.notify import send_queued
from tests.test_reports_api import FORM as LAND_FORM, submit as submit_report
from tests.test_shelters import login, make_admin

PASSWORD = "shelter password 1"
PASSWORD_HASH = hash_password(PASSWORD)       # hashing is slow on purpose, so do it once
SETTINGS = Settings()                          # defaults: 5 → 10 → 25 km, 20 minutes, 2 fake flags

REPORT_FORM = {**LAND_FORM, "latitude": "15.000000", "longitude": "88.000000"}
A = (15.020, 88.0)    # ~2.2 km
B = (15.035, 88.0)    # ~3.9 km
C = (15.070, 88.0)    # ~7.8 km
FAR = (15.450, 88.0)  # ~50 km


def make_shelter(db_conn, name, where, *, free=3, travels_km=50, species=("dog", "cat"), status="approved"):
    email = f"{name.lower()}@example.test"
    shelter_id = db_conn.execute(
        text("""
            insert into shelters (name, org_type, contact_name, phone, email, address, location,
                                  service_radius_km, species_accepted, capacity_total, capacity_available, status)
            values (:name, 'shelter', 'Test', '+919000000000', :email, 'At sea',
                    cast(extensions.st_setsrid(extensions.st_makepoint(:lng, :lat), 4326) as extensions.geography),
                    :radius, :species, 10, :free, :status)
            returning id
        """),
        {"name": name, "email": email, "lat": where[0], "lng": where[1], "radius": travels_km,
         "species": list(species), "free": free, "status": status},
    ).scalar_one()
    db_conn.execute(
        text("insert into staff_users (email, password_hash, role, shelter_id) values (:e, :h, 'shelter', :s)"),
        {"e": email, "h": PASSWORD_HASH, "s": shelter_id},
    )
    return shelter_id


def submit(client, **overrides):
    """Submit a report at sea and return (report_id, status page path)."""
    resp = submit_report(client, form={**REPORT_FORM, **overrides})
    assert resp.status_code == 303, resp.text[:300]
    return None, resp.headers["location"].split("?")[0]


def the_report(db_conn):
    return db_conn.execute(text("select * from reports where created_at = now()")).one()


def alerts(db_conn, report_id):
    """{shelter name: notification row} for a report."""
    rows = db_conn.execute(
        text("""
            select s.name, n.* from notifications n join shelters s on s.id = n.shelter_id
            where n.report_id = :id
        """),
        {"id": report_id},
    ).all()
    return {row.name: row for row in rows}


def act_as(client, shelter_name, report_id, action, **data):
    client.cookies.clear()
    login(client, f"{shelter_name.lower()}@example.test", PASSWORD)
    token = re.search(r'name="csrf_token" value="([^"]+)"', client.get("/dashboard").text).group(1)
    return client.post(f"/dashboard/reports/{report_id}/{action}",
                       data={"csrf_token": token, **data}, follow_redirects=False)


# ---------- Who gets alerted ----------

def test_nearby_shelters_alerted_space_first_then_nearest(client, db_conn):
    make_shelter(db_conn, "Alpha", A, free=0)    # nearest, but full
    make_shelter(db_conn, "Bravo", B, free=3)
    make_shelter(db_conn, "Charlie", C)          # outside the first 5 km
    submit(client)

    report = the_report(db_conn)
    assert (report.status, report.escalation_level, float(report.current_radius_km)) == ("notified", 0, 5.0)
    sent = alerts(db_conn, report.id)
    assert set(sent) == {"Alpha", "Bravo"}
    assert sent["Bravo"].rank == 1 and sent["Alpha"].rank == 2       # free space beats distance
    assert sent["Bravo"].score_at_send == 80 and sent["Bravo"].delivery_status == "queued"


def test_widens_straight_away_when_nobody_is_close(client, db_conn):
    make_shelter(db_conn, "Charlie", C)
    submit(client)
    report = the_report(db_conn)
    assert (report.escalation_level, float(report.current_radius_km)) == (1, 10.0)
    assert set(alerts(db_conn, report.id)) == {"Charlie"}


def test_respects_how_far_a_shelter_will_travel(client, db_conn):
    make_shelter(db_conn, "Alpha", A, travels_km=1)    # 2.2 km away, travels only 1 km
    submit(client)
    report = the_report(db_conn)
    assert alerts(db_conn, report.id) == {}
    assert report.needs_admin


def test_only_shelters_taking_that_animal(client, db_conn):
    make_shelter(db_conn, "Alpha", A, species=("cat",))
    make_shelter(db_conn, "Bravo", B, status="pending")
    submit(client)
    assert alerts(db_conn, the_report(db_conn).id) == {}


def test_nobody_within_25_km_goes_to_admin(client, db_conn):
    make_shelter(db_conn, "Faraway", FAR)
    submit(client)
    report = the_report(db_conn)
    assert report.needs_admin and report.status == "new"

    client.cookies.clear()
    login(client, *make_admin(db_conn))
    page = client.get("/admin").text
    # (The real database may hold other stuck reports, so look for this one, not a count.)
    assert "Reports needing attention" in page
    assert f"/admin/reports/{report.id}/photo" in page
    assert "+919876543210" in page                     # admins can call the reporter


# ---------- Accepting ----------

def test_first_to_accept_wins_and_sees_phone(client, db_conn):
    make_shelter(db_conn, "Alpha", A)
    make_shelter(db_conn, "Bravo", B)
    _, status_path = submit(client)
    report = the_report(db_conn)

    resp = act_as(client, "Bravo", report.id, "accept")
    assert resp.headers["location"].startswith("/dashboard?done=accepted")
    page = client.get("/dashboard").text
    assert "Accepted by you" in page and "+919876543210" in page and "wa.me/919876543210" in page
    assert client.get(f"/dashboard/reports/{report.id}/photo").status_code == 200

    sent = alerts(db_conn, report.id)
    assert sent["Bravo"].response == "accepted" and sent["Alpha"].response == "superseded"
    assert the_report(db_conn).status == "accepted"

    # Alpha was too slow: the report is gone from its list and can't be accepted.
    resp = act_as(client, "Alpha", report.id, "accept")
    assert "done=not_yours" in resp.headers["location"]
    page = client.get("/dashboard").text
    assert "+919876543210" not in page
    assert client.get(f"/dashboard/reports/{report.id}/photo").status_code == 404

    # The reporter sees who is coming.
    assert "Bravo has accepted this case" in client.get(status_path).text


def test_suspended_shelter_cannot_accept(client, db_conn):
    alpha = make_shelter(db_conn, "Alpha", A)
    submit(client)
    db_conn.execute(text("update shelters set status = 'suspended' where id = :id"), {"id": alpha})
    resp = act_as(client, "Alpha", the_report(db_conn).id, "accept")
    assert "done=not_yours" in resp.headers["location"]
    assert the_report(db_conn).status == "notified"


def test_handled_with_outcome(client, db_conn):
    make_shelter(db_conn, "Alpha", A)
    _, status_path = submit(client)
    report_id = the_report(db_conn).id
    act_as(client, "Alpha", report_id, "accept")

    token = re.search(r'name="csrf_token" value="([^"]+)"', client.get("/dashboard").text).group(1)
    resp = client.post(f"/dashboard/reports/{report_id}/handled",
                       data={"csrf_token": token, "outcome": "taken_in"}, follow_redirects=False)
    assert "done=handled" in resp.headers["location"]
    report = the_report(db_conn)
    assert (report.status, report.outcome) == ("handled", "taken_in")
    assert "Taken into care" in client.get(status_path).text


# ---------- Declining, fake reports, escalation ----------

def test_when_everyone_declines_search_widens_now(client, db_conn):
    make_shelter(db_conn, "Alpha", A)
    make_shelter(db_conn, "Charlie", C)
    submit(client)
    report_id = the_report(db_conn).id
    assert set(alerts(db_conn, report_id)) == {"Alpha"}

    act_as(client, "Alpha", report_id, "decline", reason="no_space")
    sent = alerts(db_conn, report_id)
    assert sent["Alpha"].response == "declined" and sent["Alpha"].decline_reason == "no_space"
    assert sent["Charlie"].escalation_level == 1                     # alerted at the 10 km radius


def test_escalates_after_20_minutes_without_answer(client, db_conn):
    make_shelter(db_conn, "Alpha", A)
    make_shelter(db_conn, "Charlie", C)
    submit(client)
    report_id = the_report(db_conn).id
    now = datetime.now(timezone.utc)

    # (Only this report's alerts are checked: the job also sees any real reports in the database.)
    escalate_overdue(db_conn, SETTINGS, now + timedelta(minutes=19))
    assert set(alerts(db_conn, report_id)) == {"Alpha"}

    escalate_overdue(db_conn, SETTINGS, now + timedelta(minutes=21))
    assert set(alerts(db_conn, report_id)) == {"Alpha", "Charlie"}    # Alpha can still accept too

    scores = db_conn.execute(
        text("select score from triage_scores where report_id = :id order by id"), {"id": report_id}
    ).scalars().all()
    assert scores == [80, 85]                                         # +5 for waiting 15+ minutes


def test_fake_report_needs_two_shelters_to_close(client, db_conn):
    make_shelter(db_conn, "Alpha", A)
    make_shelter(db_conn, "Bravo", B)
    _, status_path = submit(client)
    report_id = the_report(db_conn).id

    act_as(client, "Alpha", report_id, "false")
    assert the_report(db_conn).status == "notified"                   # one flag only hides it from Alpha
    assert "No reports waiting for you" in client.get("/dashboard").text

    resp = act_as(client, "Bravo", report_id, "false")
    assert "done=closed_false" in resp.headers["location"]
    assert the_report(db_conn).status == "false"
    assert "closed by rescuers" in client.get(status_path).text


# ---------- Emails ----------

def test_alert_email_leaves_out_private_details(client, db_conn, caplog):
    make_shelter(db_conn, "Alpha", A)
    submit(client)
    report_id = the_report(db_conn).id

    with caplog.at_level(logging.WARNING, logger="stray_rescue.email"):
        assert send_queued(db_conn, Settings(smtp_host="")) == 1
    email = caplog.text
    assert "To: alpha@example.test" in email
    assert "[CRITICAL 80] Dog · injured · 2.2 km from you" in email
    assert "9876543210" not in email                                  # no reporter phone
    assert "15.0" not in email and "88.0" not in email                # no exact location
    assert alerts(db_conn, report_id)["Alpha"].delivery_status == "logged"
    assert send_queued(db_conn, Settings(smtp_host="")) == 0          # never sent twice


def test_job_alerts_reports_that_were_never_dispatched(client, db_conn):
    submit(client)                                     # no shelters exist yet
    report_id = the_report(db_conn).id
    # Make it look like a report sent before alerting existed.
    db_conn.execute(text("update reports set needs_admin = false, last_escalated_at = null where id = :id"),
                    {"id": report_id})
    make_shelter(db_conn, "Alpha", A)

    escalate_overdue(db_conn, SETTINGS, datetime.now(timezone.utc))
    assert set(alerts(db_conn, report_id)) == {"Alpha"}
    assert the_report(db_conn).status == "notified"
