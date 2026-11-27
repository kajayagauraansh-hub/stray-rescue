# Stray Rescue

A rescue-coordination web app for stray and injured animals in India: the public
reports an animal, nearby verified shelters are alerted, and the reporter can
follow the status. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the plan.

> Work in progress. A full README (how it works, legal notes) comes in a later step.

## Run it locally

You need Python 3.12 or newer.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env        # then fill in DATABASE_URL and SECRET_KEY
.venv/bin/uvicorn app.main:app --reload
```

Open http://localhost:8000.

## Accounts

- **Shelters** apply at `/shelters/join`. They can log in straight away but stay
  *pending* until an admin approves them.
- **Admins** are created from the terminal only, so nobody can sign up as one:

  ```bash
  .venv/bin/python -m app.create_admin you@example.com
  ```

  Then log in at `/login` to review applications at `/admin`.

## Database

The database is Postgres + PostGIS on Supabase. SQL migrations live in
`migrations/` and are applied in number order.

## Tests

```bash
.venv/bin/python -m pytest
```

Database tests use the real database from `.env`, but run inside a
transaction that is rolled back, so they leave no data behind. Without a
`.env` they are skipped.
