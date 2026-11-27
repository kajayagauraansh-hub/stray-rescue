"""Shelter signup, login, admin approval and capacity updates (real database, rolled back)."""

import re

from sqlalchemy import text

from app.auth import hash_password

APPLICATION = {
    "name": "Paws Test Shelter",
    "org_type": "shelter",
    "contact_name": "Asha Rao",
    "phone": "98765 43210",
    "email": "Paws.Test@example.com",
    "password": "correct horse battery",
    "password_confirm": "correct horse battery",
    "address": "12 MG Road, Bengaluru",
    "latitude": "12.975000",
    "longitude": "77.605000",
    "service_radius_km": "15",
    "species_accepted": ["dog", "cat"],
    "capacity_total": "10",
    "capacity_available": "3",
    "registration_number": "AWBI/123",
}


def csrf_from(client, path: str) -> str:
    """Load a page and pull the CSRF token out of its form."""
    html = client.get(path).text
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def apply(client, **overrides):
    data = {**APPLICATION, **overrides}
    data.setdefault("csrf_token", csrf_from(client, "/shelters/join"))
    return client.post("/shelters/join", data=data, follow_redirects=False)


def make_admin(db_conn, email="admin@example.com", password="admin password 1"):
    db_conn.execute(
        text("insert into staff_users (email, password_hash, role) values (:e, :h, 'admin')"),
        {"e": email, "h": hash_password(password)},
    )
    return email, password


def login(client, email, password):
    return client.post(
        "/login",
        data={"email": email, "password": password, "csrf_token": csrf_from(client, "/login")},
        follow_redirects=False,
    )


def shelter_row(db_conn, email="paws.test@example.com"):
    return db_conn.execute(
        text("select * from shelters where email = :e"), {"e": email}
    ).one()


# ---------- Signup ----------

def test_application_creates_pending_shelter_and_logs_in(client, db_conn):
    resp = apply(client)
    assert resp.status_code == 303
    assert resp.headers["location"].startswith("/dashboard")

    shelter = shelter_row(db_conn)
    assert shelter.status == "pending"
    assert shelter.phone == "+919876543210"
    assert sorted(shelter.species_accepted) == ["cat", "dog"]
    assert (shelter.capacity_total, shelter.capacity_available) == (10, 3)

    user = db_conn.execute(
        text("select email, role, password_hash from staff_users where shelter_id = :id"), {"id": shelter.id}
    ).one()
    assert user.email == "paws.test@example.com"   # stored in lower case
    assert user.role == "shelter"
    assert "correct horse" not in user.password_hash and user.password_hash.startswith("$argon2")

    event = db_conn.execute(
        text("select event_type from events where shelter_id = :id"), {"id": shelter.id}
    ).one()
    assert event.event_type == "shelter_applied"

    # Already logged in: the dashboard shows the pending status.
    page = client.get("/dashboard")
    assert page.status_code == 200
    assert "being reviewed" in page.text


def test_application_needs_csrf_token(client, db_conn):
    resp = apply(client, csrf_token="wrong")
    assert resp.status_code == 403


def test_application_rejects_mismatched_passwords(client):
    resp = apply(client, password_confirm="something else entirely")
    assert resp.status_code == 422
    assert "passwords don&#39;t match" in resp.text


def test_application_rejects_more_free_than_total(client):
    resp = apply(client, capacity_available="20")
    assert resp.status_code == 422
    assert "can&#39;t be more than total" in resp.text


def test_duplicate_email_is_refused(client, db_conn):
    assert apply(client).status_code == 303
    client.cookies.clear()
    resp = apply(client, email="PAWS.TEST@example.com")
    assert resp.status_code == 409
    assert "already exists" in resp.text


# ---------- Login ----------

def test_wrong_password_is_refused(client, db_conn):
    apply(client)
    client.cookies.clear()
    resp = login(client, "paws.test@example.com", "not the password")
    assert resp.status_code == 401
    assert "don&#39;t match" in resp.text


def test_dashboard_needs_login(client):
    resp = client.get("/dashboard", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/login"


def test_login_and_logout(client, db_conn):
    apply(client)
    client.cookies.clear()
    assert login(client, "paws.test@example.com", "correct horse battery").headers["location"] == "/dashboard"
    assert client.get("/dashboard").status_code == 200

    token = csrf_from(client, "/dashboard")
    client.post("/logout", data={"csrf_token": token})
    assert client.get("/dashboard", follow_redirects=False).status_code == 303


# ---------- Capacity ----------

def test_capacity_buttons_stay_within_limits(client, db_conn):
    apply(client, capacity_total="2", capacity_available="1")
    token = csrf_from(client, "/dashboard")

    def tap(change):
        return client.post("/dashboard/capacity", data={"change": change, "csrf_token": token},
                           headers={"Accept": "application/json"}).json()

    assert tap(1) == {"available": 2, "total": 2}
    assert tap(1) == {"available": 2, "total": 2}     # can't go above total
    assert tap(-1)["available"] == 1
    assert tap(-1)["available"] == 0
    assert tap(-1)["available"] == 0                  # can't go below zero

    shelter = shelter_row(db_conn)
    changes = db_conn.execute(
        text("select old_value, new_value from capacity_updates where shelter_id = :id order by id"),
        {"id": shelter.id},
    ).all()
    assert [(c.old_value, c.new_value) for c in changes] == [(1, 2), (2, 1), (1, 0)]  # no-ops not logged


def test_lowering_total_also_lowers_free_spaces(client, db_conn):
    apply(client, capacity_total="10", capacity_available="8")
    token = csrf_from(client, "/dashboard")
    data = client.post("/dashboard/capacity/total", data={"total": 5, "csrf_token": token},
                       headers={"Accept": "application/json"}).json()
    assert data == {"available": 5, "total": 5}


# ---------- Admin ----------

def test_admin_approves_shelter(client, db_conn):
    apply(client)
    client.cookies.clear()
    email, password = make_admin(db_conn)
    assert login(client, email, password).headers["location"] == "/admin"

    page = client.get("/admin")
    assert "Paws Test Shelter" in page.text

    shelter = shelter_row(db_conn)
    token = csrf_from(client, "/admin")
    resp = client.post(f"/admin/shelters/{shelter.id}/decision",
                       data={"decision": "approve", "csrf_token": token}, follow_redirects=False)
    assert resp.status_code == 303

    shelter = shelter_row(db_conn)
    assert shelter.status == "approved"
    assert shelter.reviewed_by is not None
    events = db_conn.execute(
        text("select event_type from events where shelter_id = :id order by id"), {"id": shelter.id}
    ).scalars().all()
    assert events == ["shelter_applied", "shelter_approved"]


def test_reject_needs_a_note(client, db_conn):
    apply(client)
    client.cookies.clear()
    login(client, *make_admin(db_conn))
    shelter = shelter_row(db_conn)
    token = csrf_from(client, "/admin")
    url = f"/admin/shelters/{shelter.id}/decision"

    assert client.post(url, data={"decision": "reject", "csrf_token": token}).status_code == 400
    assert client.post(url, data={"decision": "reject", "note": "Could not verify phone",
                                  "csrf_token": token}, follow_redirects=False).status_code == 303
    assert shelter_row(db_conn).review_note == "Could not verify phone"


def test_cannot_suspend_a_pending_shelter(client, db_conn):
    apply(client)
    client.cookies.clear()
    login(client, *make_admin(db_conn))
    shelter = shelter_row(db_conn)
    resp = client.post(f"/admin/shelters/{shelter.id}/decision",
                       data={"decision": "suspend", "note": "x", "csrf_token": csrf_from(client, "/admin")})
    assert resp.status_code == 409
    assert shelter_row(db_conn).status == "pending"


def test_shelter_account_cannot_open_admin(client, db_conn):
    apply(client)    # logged in as the new shelter
    assert client.get("/admin").status_code == 403


# ---------- Switching accounts in one browser ----------

def test_shelter_can_switch_to_admin_in_same_browser(client, db_conn):
    """Regression: after applying, /login used to bounce you to the shelter dashboard."""
    email, password = make_admin(db_conn)
    apply(client)                                  # now logged in as the shelter

    page = client.get("/login", follow_redirects=False)
    assert page.status_code == 200                 # the form is shown, not a redirect
    assert "logged in as <strong>paws.test@example.com</strong>" in page.text

    resp = login(client, email, password)
    assert resp.headers["location"] == "/admin"
    assert client.get("/admin").status_code == 200


def test_out_of_date_login_form_shows_form_again(client, db_conn):
    """Regression: a login form opened before you applied in another tab gave a dead-end 403."""
    email, password = make_admin(db_conn)
    old_token = csrf_from(client, "/login")        # login page opened first…
    apply(client)                                  # …then applied in another tab (new session)

    resp = client.post("/login", data={"email": email, "password": password,
                                       "csrf_token": old_token}, follow_redirects=False)
    assert resp.status_code == 400
    assert "session changed in another tab" in resp.text
    assert 'name="csrf_token"' in resp.text        # a fresh form to try again

    # Submitting the fresh form works.
    fresh = re.search(r'name="csrf_token" value="([^"]+)"', resp.text).group(1)
    resp = client.post("/login", data={"email": email, "password": password,
                                       "csrf_token": fresh}, follow_redirects=False)
    assert resp.headers["location"] == "/admin"


def test_admins_only_page_offers_account_switch(client, db_conn):
    apply(client)
    page = client.get("/admin")
    assert page.status_code == 403
    assert "Log in with a different account" in page.text
