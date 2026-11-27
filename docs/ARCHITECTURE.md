# Architecture plan (v1)

Status: reviewed and approved on 2026-11-23.

## Goal

A rescue-coordination web app for stray and injured animals in India. A member
of the public reports an animal; nearby verified shelters are alerted, ranked by
distance and free capacity; one accepts; the reporter can follow the status.

## Tech choices

| Area | Choice | Why |
|---|---|---|
| Backend | FastAPI, SQLAlchemy, Alembic, Pydantic | Standard Python web stack |
| Database | Postgres + PostGIS on Supabase | Location queries ("shelters within 5 km"); plain Postgres access, no Supabase-specific libraries, so we can move later |
| Frontend | Server-rendered Jinja2 pages + a little JS; Leaflet + OpenStreetMap for the map pin (loaded only near the form). One scrolling page (Home, How it works, Report, Mission, Shelters) with liquid-glass panels, 3D tilt and scroll animations; an automatic "lite mode" drops the effects on slow or data-saver connections | No build step, all Python; rich design without hurting low-data users |
| Artwork | Higgsfield-generated images, added once credits are available (CSS/SVG stand-ins until then) | Distinctive visuals |
| Photos | Resized in the browser (~200 KB) before upload; EXIF metadata stripped on the server | Low data use; EXIF can contain GPS |
| Notifications | Email + WhatsApp click-to-chat (`wa.me`) links | Free, no approvals. WhatsApp Business API / SMS (DLT) later |
| Escalation | Background job every minute | Escalation logic is a plain, testable function |
| Logins | Shelters and admins only (email + hashed password). Reporters are anonymous and get a private tracking link | No public accounts in v1 |

## Report lifecycle

```
Reporter submits form ──► checks: photo present? rate limit OK?
        │
        ▼
  Save report + log event ──► Triage: urgency score + reasons (saved)
        │
        ▼
  Find approved shelters within 5 km that accept this species
  Rank by distance and free capacity ──► email + dashboard alert
        │
        ├─ Shelter accepts  ──► other alerts marked "taken"; reporter sees "Accepted"
        ├─ Shelter declines ──► logged with reason; others can still accept
        ├─ "False report"   ──► counts toward spam detection
        └─ No accept in 20 min ──► widen to 10 km, then 25 km, then flag for admin
                                   (radius and timing are settings)
Accepted ──► Handled (with outcome) ──► closed
```

## Two separate scores

- **Urgency score**: about the animal only. Decides how urgent a case is.
- **Match ranking**: about the shelter (distance, free capacity). Decides who
  is alerted first.

Keeping them apart stops a case from looking less urgent just because nearby
shelters are full.

Draft urgency rules (finalised in Step 4):

- Condition: injured +40, sick +30, mother with young +30, abandoned +20, other +5
- Yes/no questions: bleeding +20, can't stand or walk +20, hit by vehicle +15,
  in traffic or danger +15, very young animal +15
- Waiting: +5 per 15 minutes without acceptance, max +30

Every score is stored with its reasons (e.g. `["Injured (+40)", "Bleeding (+20)"]`)
and a `rules_version`.

## Database schema

```
shelters            id, name, org_type (shelter/rescuer/vet), contact_name, phone, email,
                    address, location GEOGRAPHY(Point), service_radius_km,
                    species_accepted TEXT[], capacity_total, capacity_available,
                    capacity_updated_at, status (pending/approved/rejected/suspended),
                    applied_at, approved_at, approved_by, verification_notes

staff_users         id, email, password_hash, role (shelter/admin), shelter_id, created_at

reports             id (UUID), tracking_token_hash, animal_type, condition,
                    description, flags JSONB, photo_path,
                    location GEOGRAPHY(Point), area_label (approximate, public-safe),
                    reporter_phone (nullable, never public), reporter_ip_hash,
                    status (new/notified/accepted/handled/false/expired),
                    escalation_level, current_radius_km, accepted_by_shelter_id,
                    created_at, accepted_at, handled_at, outcome

triage_scores       id, report_id, score, reasons JSONB, rules_version, computed_at

notifications       id, report_id, shelter_id, escalation_level, distance_m,
                    rank, capacity_at_send, channel, sent_at,
                    response (pending/accepted/declined/false_report/superseded),
                    decline_reason, responded_at

capacity_updates    id, shelter_id, old_value, new_value, changed_by, changed_at

events              id, report_id, shelter_id, actor_type, actor_id, event_type,
                    data JSONB, created_at   -- append-only audit log / training data

rate_limit_hits     key (ip_hash or phone_hash), window_start, count
```

## Privacy rules

- The reporter's status page shows only status and approximate area.
- Exact location goes only to approved shelters that were alerted.
- The reporter's phone is shown only to the shelter that accepts.
- IP addresses are stored only as hashes.
- Photo EXIF metadata (which can include GPS) is removed on upload.

## Legal and ethical notes

- The report form shows a notice: healthy community dogs are sterilised,
  vaccinated and returned under the Animal Birth Control Rules 2023, so please
  report only injured, sick, abandoned or vulnerable animals.
- **Needs a real legal check before any public launch:** ABC Rules 2023 and
  Supreme Court orders on stray dogs and feeding; the DPDP Act 2023 for phone
  numbers and locations; the basis on which we "verify" shelters.

## Out of scope for v1

Adoption listings, donations, ads, payments, public user accounts, AI/ML models.
