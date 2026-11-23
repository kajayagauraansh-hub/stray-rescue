-- 001: Reports, the event log, and rate limiting.
-- Shelter tables arrive in 002 (Step 3). Triage and notification tables later.

create extension if not exists postgis with schema extensions;

create table reports (
    id                   uuid primary key default gen_random_uuid(),
    -- The reporter's private link contains a random token; we store only its hash,
    -- so a database leak does not reveal working tracking links.
    tracking_token_hash  text not null unique,

    animal_type          text not null check (animal_type in ('dog', 'cat', 'cow', 'bird', 'other')),
    condition            text not null check (condition in
                             ('injured', 'sick', 'abandoned', 'mother_with_young', 'other')),
    description          text not null check (char_length(description) between 5 and 1000),
    -- Yes/no answers from the form, e.g. {"bleeding": true, "cant_walk": false}.
    flags                jsonb not null default '{}'::jsonb,
    photo_path           text not null,

    -- Exact location: only ever shown to approved shelters.
    location             extensions.geography(Point, 4326) not null,
    location_accuracy_m  integer,
    -- Approximate area that is safe to show publicly (e.g. "Near Indiranagar").
    area_label           text,

    reporter_phone       text,   -- optional, never shown publicly
    reporter_ip_hash     text not null,

    status               text not null default 'new' check (status in
                             ('new', 'notified', 'accepted', 'handled', 'false', 'expired')),
    escalation_level     smallint not null default 0,
    current_radius_km    numeric(5, 1) not null default 5,
    accepted_by_shelter_id uuid,  -- foreign key added once the shelters table exists

    created_at           timestamptz not null default now(),
    accepted_at          timestamptz,
    handled_at           timestamptz,
    outcome              text
);

create index reports_location_idx on reports using gist (location);
create index reports_status_idx on reports (status, created_at);

-- Append-only audit log. Every report, score and shelter decision is written here;
-- this is the raw material for training a model later.
create table events (
    id          bigint generated always as identity primary key,
    report_id   uuid references reports (id),
    shelter_id  uuid,
    actor_type  text not null check (actor_type in ('reporter', 'system', 'shelter', 'admin')),
    actor_id    text,
    event_type  text not null,
    data        jsonb not null default '{}'::jsonb,
    created_at  timestamptz not null default now()
);

create index events_report_idx on events (report_id, created_at);

-- Counts submissions per key (hashed IP or hashed phone) per time window.
create table rate_limit_hits (
    key           text not null,
    window_start  timestamptz not null,
    count         integer not null default 0,
    primary key (key, window_start)
);

-- Supabase exposes tables in the public schema through its auto-generated web API.
-- Our FastAPI server connects to the database directly, so we switch on row-level
-- security with no policies: the public API can then read and write nothing.
alter table reports enable row level security;
alter table events enable row level security;
alter table rate_limit_hits enable row level security;
