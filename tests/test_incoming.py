"""What shelters see on their dashboard: nearby open reports, scored, with reasons.

These tests run against the real database, which may hold real reports. So the
test shelter and reports sit in the Bay of Bengal (inside India's bounding box,
but where no real report will ever be), keeping the results predictable.
"""

import re

from sqlalchemy import text

from tests.test_reports_api import FORM as LAND_FORM, submit as submit_report
from tests.test_shelters import apply as apply_shelter

SEA = {"latitude": "15.000000", "longitude": "88.000000"}          # the test shelter
FORM = {**LAND_FORM, "latitude": "15.008000", "longitude": "88.006000"}   # ~1 km away
FAR = {"latitude": "17.500000", "longitude": "88.000000"}          # ~280 km away


def apply(client, **overrides):
    return apply_shelter(client, **{**SEA, **overrides})


def submit(client, form=FORM, **kwargs):
    return submit_report(client, form=form, **kwargs)


def approve(db_conn):
    db_conn.execute(text("update shelters set status = 'approved' where email = 'paws.test@example.com'"))


def report_ids(db_conn):
    # now() is fixed for the whole transaction, so this matches only this test's reports.
    # Sorted south to north, so the nearby report comes before FAR.
    return db_conn.execute(text("""
        select id from reports where created_at = now()
        order by extensions.st_y(location::extensions.geometry)
    """)).scalars().all()


def test_approved_shelter_sees_nearby_report_with_reasons(client, db_conn):
    apply(client)          # shelter ~1 km from the report, takes dogs and cats
    approve(db_conn)
    assert submit(client).status_code == 303

    page = client.get("/dashboard").text
    assert "Dog · injured" in page
    assert re.search(r"<b>80</b>", page)                  # 40 + 20 + 20
    assert "+40</b> Injured" in page and "+20</b> Bleeding" in page
    assert "km away" in page
    assert "9876543210" not in page                       # phone stays hidden until accepted


def test_most_urgent_report_comes_first(client, db_conn):
    apply(client)
    approve(db_conn)
    submit(client, form={**FORM, "condition": "other", "flags": [], "phone": "",
                         "description": "Dog looks thin"})
    submit(client, form={**FORM, "phone": ""})            # injured, bleeding, can't walk

    page = client.get("/dashboard").text
    assert page.index("Dog · injured") < page.index("Dog · other")
    assert "ABC Rules" in page                            # the note on the low report


def test_far_away_report_is_not_shown(client, db_conn):
    apply(client)          # travels 15 km
    approve(db_conn)
    submit(client, form={**FORM, **FAR})
    assert "No reports waiting for you" in client.get("/dashboard").text


def test_animals_the_shelter_does_not_take_are_not_shown(client, db_conn):
    apply(client)          # dogs and cats only
    approve(db_conn)
    submit(client, form={**FORM, "animal_type": "cow"})
    assert "No reports waiting for you" in client.get("/dashboard").text


def test_accepted_reports_leave_the_list(client, db_conn):
    apply(client)
    approve(db_conn)
    submit(client)
    db_conn.execute(text("update reports set status = 'accepted'"))
    assert "No reports waiting for you" in client.get("/dashboard").text


def test_pending_shelter_sees_nothing(client, db_conn):
    apply(client)          # still pending
    submit(client)
    page = client.get("/dashboard").text
    assert "Once you're approved" in page
    assert "Dog · injured" not in page

    report_id = report_ids(db_conn)[0]
    assert client.get(f"/dashboard/reports/{report_id}/photo").status_code == 404


def test_photo_only_for_shelters_that_can_see_the_report(client, db_conn):
    apply(client)
    approve(db_conn)
    submit(client)                                                                  # nearby
    submit(client, form={**FORM, **FAR})
    nearby_id, far_id = report_ids(db_conn)

    photo = client.get(f"/dashboard/reports/{nearby_id}/photo")
    assert photo.status_code == 200
    assert photo.headers["content-type"] == "image/jpeg"
    assert client.get(f"/dashboard/reports/{far_id}/photo").status_code == 404


def test_photo_needs_login(client, db_conn):
    submit(client)
    report_id = report_ids(db_conn)[0]
    resp = client.get(f"/dashboard/reports/{report_id}/photo", follow_redirects=False)
    assert resp.status_code == 303 and resp.headers["location"] == "/login"
