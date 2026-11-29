# Architecture (v1, as built)

The original plan was reviewed on 2026-11-23. This document describes what was actually built,
and the decisions made along the way. For an overview and setup, see the [README](../README.md).

## Components

```
Browser (phone-first)
  │  server-rendered HTML + a little JS (Leaflet map, photo resize, instant capacity buttons)
  ▼
FastAPI app  (app/main.py)
  ├─ public:   / (one scrolling page + report form) · POST /report · /status/{token}
  ├─ shelters: /shelters/join · /login · /dashboard (+ accept/decline/false/handled, capacity)
  ├─ admin:    /admin (shelter decisions, stuck reports)
  └─ background job every 10 s (app/jobs.py)
        ├─ escalate overdue reports      (advisory lock: one runner at a time)
        └─ send queued alert emails      (outbox)
  │
  ▼
Postgres + PostGIS on Supabase (Mumbai), connected as the limited role `stray_app`
Photos in the `photos` table (older ones in uploads/), served only through permission-checked routes
```

## Key decisions

| Decision | Why |
|---|---|
| Server-rendered pages, no JS framework | Small pages for low data, no build step, one language (Python) |
| SQLAlchemy Core with plain SQL, no ORM | The SQL you read is the SQL that runs, which suits learning and PostGIS |
| Plain SQL migration files, not Alembic | Easier to read; applied in number order |
| Urgency score separate from shelter matching | Full shelters shouldn't make an animal look less urgent |
| Alert everyone in range at once; first to accept wins | Speed matters more than a polite queue |
| Escalate on timeout **or** when everyone declines | No point waiting 20 minutes once everyone has said no |
| Two shelters to close a report as fake | One careless click can't bury a real case |
| Email outbox, sent by a background job | Never email about something that was rolled back |
| Limited DB role; append-only logs | The app can't rewrite its own history (training data, audits) |
| Lite mode for slow/data-saver connections | Rich design without hurting people on 3G |
| Live triage on page load, saved at submit and each escalation | Always-current waiting points without writing a row on every page view |

## Database schema

Migrations: `001_reports` → `002_shelters` → `003_app_role` → `004_triage_scores` → `005_notifications` → `006_phone_codes` → `007_photos`.
Row-level security is on for every table. Only `stray_app` has policies, so Supabase's public API sees nothing.

```
reports            id uuid · tracking_token_hash · animal_type · condition · description
                   flags jsonb · photo_path · location geography(Point) · location_accuracy_m
                   area_label (reporter's landmark) · reporter_phone · reporter_ip_hash
                   status (new/notified/accepted/handled/false/expired)
                   escalation_level · current_radius_km · last_escalated_at · needs_admin
                   accepted_by_shelter_id → shelters · created_at · accepted_at · handled_at · outcome

shelters           id uuid · name · org_type (shelter/rescuer/vet) · contact_name · phone · email
                   address · location geography(Point) · service_radius_km · species_accepted text[]
                   capacity_total · capacity_available · capacity_updated_at
                   registration_number · website_or_social · about
                   status (pending/approved/rejected/suspended) · applied_at
                   reviewed_at · reviewed_by → staff_users · review_note

staff_users        id uuid · email (unique, case-insensitive) · password_hash (argon2)
                   role (shelter/admin) · shelter_id → shelters · created_at · last_login_at

notifications      id · report_id → reports · shelter_id → shelters  (unique pair)
                   escalation_level · radius_km · distance_m · rank · capacity_at_send · score_at_send
                   channel · delivery_status (queued/sent/logged/failed) · created_at · sent_at
                   response (pending/accepted/declined/false_report/superseded)
                   decline_reason · responded_at

triage_scores      id · report_id → reports · score · level · reasons jsonb · rules_version · computed_at
capacity_updates   id · shelter_id → shelters · old_value · new_value · changed_by → staff_users · changed_at
events             id · report_id · shelter_id · actor_type · actor_id · event_type · data jsonb · created_at
rate_limit_hits    key (hashed IP / phone) · window_start · count
phone_codes        id · phone_hash · code_hash · created_at · expires_at · attempts · verified_at
photos             name (= reports.photo_path) · data bytea (cleaned JPEG) · created_at
```

**What `stray_app` may do:** select / insert / update on `reports`, `shelters`, `staff_users`,
`notifications`, `phone_codes` and `rate_limit_hits` (plus delete on `rate_limit_hits`); **select and insert
only** on `events`, `triage_scores`, `capacity_updates` and `photos`.

## Report lifecycle

```
new ──dispatch──► notified ──accept──► accepted ──mark handled──► handled
 │                   │  ▲
 │                   │  └─ escalate (20 min, or all declined): next radius
 │                   └─ 2 × "fake" ──► false
 └─ nobody within the last radius ──► needs_admin = true (status unchanged;
                                      earlier-alerted shelters can still accept)
```

## Who can see what

| Data | Public | Reporter (status link) | Alerted shelter | Accepting shelter | Admin |
|---|---|---|---|---|---|
| Report exists, animal, condition | – | ✓ | ✓ | ✓ | ✓ |
| Score and reasons | – | – | ✓ | ✓ | ✓ (stuck reports) |
| Exact location, photo | – | – | ✓ | ✓ | ✓ (stuck reports) |
| Reporter's phone | – | – | – | ✓ | ✓ (stuck reports) |
| Accepting shelter's name, outcome | – | ✓ | – | ✓ | – |

These rules live in `app/incoming.py` (shelters) and the admin and status routes.

## Known gaps

See "Before any public launch" in the README. The most important are the legal review,
HTTPS, real email, object storage for photos, data retention, and admin actions for stuck reports.
