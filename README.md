# Stray Rescue

**A rescue-coordination web app for stray and injured animals in India.**
Anyone who finds an animal in trouble can report it in under a minute, with a photo and a pin
on the map. Verified shelters nearby are alerted, most urgent cases first. If nobody responds,
the search widens. The reporter follows what happens through a private link.

> **Status: student prototype (MVP).** It works end to end, but it is **not ready for public use**.
> Read [Before any public launch](#before-any-public-launch), especially the legal check.

---

## Contents

- [The problem](#the-problem)
- [What it does](#what-it-does)
- [How it works](#how-it-works)
- [Triage: how urgency is scored](#triage-how-urgency-is-scored)
- [Privacy and safety](#privacy-and-safety)
- [Languages](#languages)
- [Legal and ethical notes](#legal-and-ethical-notes)
- [Tech stack](#tech-stack)
- [Run it locally](#run-it-locally)
- [Set up a new database](#set-up-a-new-database)
- [Configuration](#configuration)
- [Tests](#tests)
- [Project layout](#project-layout)
- [Data for a future model](#data-for-a-future-model)
- [Before any public launch](#before-any-public-launch)
- [Ideas for later](#ideas-for-later)

---

## The problem

When someone in India finds an injured or abandoned street animal, there's no simple way to
reach a rescuer who is nearby, verified and has space. Reports get posted in WhatsApp groups,
scroll out of sight and are lost. Shelters can't see which cases are urgent, or tell the public
whether they have room.

## What it does

| For | They can |
|---|---|
| **The public** (no account) | Report an animal: photo (from the gallery or the camera), map pin, animal type, condition, quick yes/no questions, short description in any language, and a phone number. Then follow the report on a private status page. Every page can be read in 12 Indian languages. |
| **Shelters and rescuers** | Apply to join, and once approved: get email alerts, see nearby cases sorted by urgency with the reasons, **accept** / **decline** / **flag as fake**, call or WhatsApp the reporter after accepting, mark cases handled, and update free spaces with two taps. |
| **Admins** | Approve, reject, suspend or reinstate shelters, and pick up reports that no shelter could take. |

Out of scope for this version: adoption, donations, ads, payments, public user accounts and
machine learning.

## How it works

```
 Reporter                      App                                   Shelters
 ────────                      ───                                   ────────
 photo + pin + details  ──►  checks (photo, rate limit, spam trap)
                             saves report ─► triage score + reasons
                             finds approved shelters within 5 km
                             that take this animal and travel that far
                             ranks: free space first, then nearest  ──►  email alert
                                                                          (urgency, reasons, distance)
 private status link   ◄──   "3 nearby rescuers alerted"                  dashboard card:
                                                                          photo · map · reasons
                             ┌─ accepted ─► others' alerts closed   ◄──  Accept
                             │            reporter's phone shown to
                             │            the accepting shelter only
                             ├─ all declined, or 20 min, no answer
                             │     ─► widen to 10 km, then 25 km    ◄──  Decline (with reason)
                             │     ─► then flag for an admin
                             └─ 2 shelters say "fake" ─► closed     ◄──  Looks fake
 "Paws & Care accepted"  ◄──  ...                                   ◄──  Mark handled (outcome)
 "Outcome: taken into care"
```

Some details that matter:

- **Alerting everyone in range at once.** Speed beats politeness in an emergency, so every
  matching shelter in the current radius is alerted together, and the first to accept wins.
  The database makes sure only one shelter can win.
- **Escalation** runs as a background job every 10 seconds inside the server, or once with
  `python -m app.jobs` (for a cron job). A Postgres advisory lock stops two copies of the app
  from escalating the same report twice.
- **Emails use an outbox.** Alerts are saved as `queued` in the same transaction as the report,
  then sent by the background job, so no email is sent for something that wasn't saved. Until
  you configure SMTP, emails are printed in the server log.
- **One stray "fake" click can't bury a real case.** A report is only closed as false once two
  different shelters flag it. One flag just hides it from the shelter that flagged it.

## Triage: how urgency is scored

Simple, readable rules, no machine learning. All in [`app/triage.py`](app/triage.py):

| Rule | Points |
|---|---|
| Condition: injured · sick · mother with young · abandoned · other | +40 · +30 · +30 · +20 · +5 |
| Bleeding · can't stand or walk | +20 each |
| Hit by a vehicle · in traffic or danger · very young animal | +15 each |
| Waiting without a rescuer | +5 per 15 minutes, up to +30 |

- **Levels:** 70+ critical · 45+ urgent · 25+ moderate · below 25 low. The score is capped at 100.
- **Every score shows its reasons,** and they always add up, e.g. `+40 Injured · +20 Bleeding ·
  +15 Hit by a vehicle = 75 critical`.
- **ABC Rules note:** an "other" report with nothing ticked gets 0 extra points and a note that
  healthy community animals stay in their area, in line with the ABC Rules (see below).
- **Urgency and shelter matching are separate.** The score is about the animal only.
  Shelter capacity and distance decide who is alerted first. That way a case doesn't look less
  urgent just because nearby shelters are full.
- **History is kept.** Every score is saved with a `rules_version` (currently `v1`), and a fresh
  score is saved at each escalation.

## Privacy and safety

- **Reporter's phone** is required, to discourage fake reports and so the rescuer can call for
  directions. It is shown **only** to the shelter that accepts the report
  (and to admins for stuck cases), never on public pages or in emails or logs.
- **Exact locations** are shown only to approved shelters that were alerted. Emails contain
  distance, not location.
- **Photos** are resized and **stripped of EXIF metadata** (which can include GPS) on upload,
  and are never public. They are only served to shelters allowed to see that report.
- **IP addresses and phone numbers used for rate limits** are stored only as keyed hashes.
- **Shelter verification:** new shelters are *pending* until an admin approves them. Admins
  can suspend them at any time, and suspended shelters immediately lose access to reports.
- **Logins:** Argon2 password hashing, signed session cookies, CSRF tokens on every form, and
  rate limits on login and signup. Admins can only be created from the terminal.
- **Database access:** the app connects as a limited role (`stray_app`). It can only **add** to
  the event log, score history and capacity history, never edit or delete them. Supabase's
  public web API can't read any table (row-level security).
- **Anti-spam:** a photo is required; there are rate limits per IP and per phone, a hidden
  honeypot field for bots, a required phone number, and the two-shelter fake-report rule.
  The phone number is **not verified** (no SMS code yet), so it raises the effort of faking a
  report rather than proving who sent it.
- **Translation is opt-in.** Nothing loads from Google until someone picks a language. After
  that, the page's text is sent to Google Translate to be translated. Phone numbers, emails,
  shelter names and private links are marked `notranslate` and are never sent for translation.

## Languages

A **🌐 language picker** in the top bar of every page offers English, हिन्दी, বাংলা, मराठी, తెలుగు,
தமிழ், ગુજરાતી, اردو, ಕನ್ನಡ, ଓଡ଼ିଆ, മലയാളം, ਪੰਜਾਬੀ and অসমীয়া (each in its own script, so people can
find theirs). It uses Google's free website translator ([`app/static/translate.js`](app/static/translate.js)):

- Picking a language saves the choice in the browser and reloads the page translated. Later
  pages stay in that language. Picking English turns it off completely: Google's script isn't
  loaded at all, so leftover Google cookies (which Safari can keep) can't keep a page translated.
- Reporters can **write their description in any language**. Shelters can switch their dashboard
  to their own language to read it.
- A note in the footer says the translation is automatic and the English version is the official one.
- Limits: machine translation can be wrong, especially for legal text. Text inside form boxes
  (placeholders) isn't translated. Google stopped officially offering this widget to new
  websites, so it could stop working; the long-term fix is proper, human-checked translations.

## Legal and ethical notes

> ⚠️ **This is not legal advice. Get a review by a qualified lawyer in India before any public
> launch.** The points below are what that review should cover, not conclusions.

- **Animal Birth Control (ABC) Rules, 2023.** Healthy community dogs are normally sterilised,
  vaccinated and returned to their own area, not removed. The app is built to prioritise
  **injured, sick, abandoned or vulnerable** animals, shows a notice about this on the report
  form, and scores "nothing wrong" reports low. It should never become a tool for removing
  healthy, settled community dogs. Check the current rules and how they apply to the app.
- **Supreme Court orders on stray dogs and feeding.** The Supreme Court of India has issued
  orders on stray dogs and on feeding them, and these can change. Check the latest position and
  whether it affects what the app should allow or say.
- **Prevention of Cruelty to Animals Act, 1960,** which the ABC Rules sit under. Check what
  duties apply to rescuers and shelters acting on reports.
- **Digital Personal Data Protection (DPDP) Act, 2023.** The app handles personal data: phone
  numbers, precise locations and photos. A review should cover: a clear notice and consent on the
  report form, purpose limitation, how long data is kept and when it's deleted, how people can
  ask for their data to be removed, and the agreements with shelters who receive it.
- **Shelter verification.** Decide and document the basis for approving a shelter (for example
  AWBI recognition, registration as a trust or society, or references), and what the app
  promises, or doesn't, about the shelters it lists.
- **Not an emergency service.** The app should say clearly that it doesn't guarantee a rescue,
  and point people to local helplines.
- **Third-party services:** OpenStreetMap's tile usage policy (heavy traffic needs its own tile
  provider), Google Maps links, and the terms of whatever email/SMS provider is used.

## Tech stack

| Part | Choice |
|---|---|
| Backend | Python, **FastAPI**, SQLAlchemy Core (plain SQL), Pydantic |
| Database | **Postgres + PostGIS** on Supabase (Mumbai region), used as plain Postgres |
| Frontend | Server-rendered **Jinja2** pages, a little vanilla JavaScript, **Leaflet** + OpenStreetMap |
| Design | One scrolling page with liquid-glass panels, 3D tilt and scroll animations; an automatic **lite mode** drops the effects on slow or data-saver connections |
| Auth | Argon2 (`argon2-cffi`), signed session cookie (`itsdangerous`) |
| Photos | Pillow (resize, strip metadata) |
| Translation | Google's website translator, loaded only when someone picks a language |
| Tests | pytest, 81 tests, against the real database inside rolled-back transactions |

No JavaScript build step. The map library only downloads when you scroll near the form.

## Run it locally

You need **Python 3.12 or newer** (developed and tested on 3.14) and a database set up as
described below, or an existing `.env`.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --reload
```

Open http://localhost:8000.

**Create your admin account** (it asks for a password):

```bash
.venv/bin/python -m app.create_admin you@example.com
```

**Try the whole flow:**

1. In a private browser window, apply as a shelter at `/shelters/join`. Pin it near where you'll report.
2. In a normal window, log in at `/login` as admin and approve it at `/admin`.
3. Report an animal on the home page within 5 km of the shelter.
4. Watch the server terminal: the alert email is printed there within about 10 seconds.
5. Log in as the shelter, accept the report, then mark it handled.
6. Open the reporter's status link to see the rescuer and outcome.

## Set up a new database

1. Create a Supabase project (or any Postgres with PostGIS).
2. In the SQL editor, run `migrations/001_reports.sql` and `002_shelters.sql`.
3. Create the app's limited database login. This writes `.env` and prints one SQL line;
   run that line in the SQL editor:

   ```bash
   python3 scripts/create_db_login.py --project-ref <project-id> --pooler-host <pooler-host>
   ```

   Both values are in Supabase under **Connect → Session pooler**. The password stays on your
   computer; Supabase only receives a one-way verifier.
4. Run `003_app_role.sql`, `004_triage_scores.sql` and `005_notifications.sql`.
5. Check it works: `.venv/bin/python -m pytest` should pass.

## Configuration

Set in `.env` (see [`.env.example`](.env.example)). Only the first two are required.

| Setting | Default | What it does |
|---|---|---|
| `DATABASE_URL` | — | Postgres connection (session pooler, `stray_app` login) |
| `SECRET_KEY` | — | Signs login cookies; keys the IP/phone hashes |
| `COOKIE_SECURE` | `false` | Set `true` once served over HTTPS |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `EMAIL_FROM` | empty | Real email. Empty `SMTP_HOST` = print emails to the log |
| `PUBLIC_BASE_URL` | `http://localhost:8000` | Used for links in emails |
| `ESCALATION_RADII_KM` | `[5, 10, 25]` | Search radii, tried in order |
| `ESCALATE_AFTER_MINUTES` | `20` | Wait before widening the search |
| `FALSE_REPORT_THRESHOLD` | `2` | Shelters needed to close a report as fake |
| `MAX_REPORTS_PER_IP_PER_HOUR` | `5` | Anti-spam limit per IP address |
| `MAX_REPORTS_PER_PHONE_PER_DAY` | `5` | Anti-spam limit per phone number |

## Tests

```bash
.venv/bin/python -m pytest
```

- **81 tests:** triage rules with worked examples, form validation, photo cleaning, logins and
  CSRF, shelter signup and approval, capacity, who-sees-what, alerting and ranking,
  escalation timing, accept races, fake-report rule, and email contents.
- **Database tests use the real database but leave nothing behind:** each one runs inside a
  transaction that is rolled back. They place their test shelters and reports in the Bay of
  Bengal, so real data never affects the results.
- Without a `.env`, the database tests are skipped and the rest still run.

## Project layout

```
app/
  main.py            app setup: sessions, routes, error pages, background jobs
  config.py          settings from .env
  reports.py         public report form, saving, status page
  schemas.py         form validation and friendly error messages
  photos.py          photo checks, resizing, metadata stripping
  triage.py          ★ urgency rules and scoring
  dispatch.py        ★ who to alert, ranking, escalation
  responses.py       accept / decline / fake / handled
  incoming.py        what each shelter may see
  notify.py          alert emails (outbox)
  jobs.py            background job loop
  auth.py            passwords, sessions, CSRF
  accounts.py        login / logout
  shelters.py        shelter applications
  dashboard.py       shelter dashboard
  admin.py           admin page
  create_admin.py    make an admin from the terminal
  templates/         Jinja2 pages
  static/            CSS and JavaScript
migrations/          SQL, applied in number order
scripts/             one-off setup helpers
tests/               pytest suite
docs/ARCHITECTURE.md design decisions and database schema
```

## Data for a future model

Machine learning is out of scope for v1, but the app records the data a model would need. It
does this **append-only**, so it can't be rewritten:

| Table | What it records |
|---|---|
| `events` | Every report, score, alert, escalation, response and admin decision, with timestamps |
| `triage_scores` | Every score given, with its reasons and rules version |
| `notifications` | Each alert: rank, distance, free space and score at send time, response, reason, response time |
| `capacity_updates` | How shelters' free space changes over time |

Questions this could answer later: which shelters are likely to accept which cases, how
long cases wait, and whether the rules rank urgency the way rescuers act on it. Any model
should be checked for unfair patterns, for example areas or animals that are consistently
ignored, before it influences who gets help. Photos and phone numbers need a privacy review
before they are used for training.

## Before any public launch

- [ ] **Legal review** (see [Legal and ethical notes](#legal-and-ethical-notes)), plus a privacy
      notice and consent text on the report form
- [ ] HTTPS hosting, with `COOKIE_SECURE=true`
- [ ] A real email provider, and checks that alerts actually arrive
- [ ] Photos stored in object storage (e.g. Supabase Storage) instead of the server's disk
- [ ] Data retention: delete or anonymise phone numbers and photos after a set time
- [ ] Database backups, error monitoring, and an alert if the background job stops
- [ ] Admin tools to close or reassign stuck reports (today admins can see them, not act on them)
- [ ] A clear "not an emergency service" message with local helpline numbers
- [ ] Human-checked translations of the key texts (especially the ABC Rules notice and the
      privacy notice), instead of relying only on machine translation, plus an accessibility review
- [ ] Phone verification by SMS code (OTP), if fake reports are still a problem. In India, SMS
      needs DLT registration and costs money per message
- [ ] A small pilot with a few real shelters before opening to the public

## Ideas for later

- WhatsApp Business or SMS alerts (SMS in India needs DLT registration)
- Installable PWA with offline drafts for weak connections
- Spotting repeat fake reporters from shelter flags
- Images generated for the landing page (slots are already marked in the templates)
- A model trained on the logged data, compared against the rule-based triage

---

*Built as a student learning project. Contributions and feedback are welcome.*
