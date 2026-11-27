-- 002: Shelters, staff logins (shelter staff and admins), and capacity history.

create table shelters (
    id                  uuid primary key default gen_random_uuid(),
    name                text not null check (char_length(name) between 2 and 120),
    org_type            text not null check (org_type in ('shelter', 'rescuer', 'vet')),
    contact_name        text not null,
    phone               text not null,
    email               text not null,
    address             text not null,
    location            extensions.geography(Point, 4326) not null,
    service_radius_km   numeric(5, 1) not null default 10 check (service_radius_km > 0 and service_radius_km <= 100),
    species_accepted    text[] not null check (cardinality(species_accepted) > 0),

    capacity_total      integer not null check (capacity_total >= 0),
    capacity_available  integer not null check (capacity_available >= 0 and capacity_available <= capacity_total),
    capacity_updated_at timestamptz not null default now(),

    -- Helps the admin verify the applicant (fraud risk).
    registration_number text,
    website_or_social   text,
    about               text,

    status              text not null default 'pending'
                            check (status in ('pending', 'approved', 'rejected', 'suspended')),
    applied_at          timestamptz not null default now(),
    reviewed_at         timestamptz,
    reviewed_by         uuid,       -- the admin; foreign key added below
    review_note         text
);

create index shelters_location_idx on shelters using gist (location);
create index shelters_status_idx on shelters (status);

-- People who log in: shelter staff (linked to one shelter) and admins.
create table staff_users (
    id             uuid primary key default gen_random_uuid(),
    email          text not null,
    password_hash  text not null,
    role           text not null check (role in ('shelter', 'admin')),
    shelter_id     uuid references shelters (id),
    created_at     timestamptz not null default now(),
    last_login_at  timestamptz,
    check (role = 'admin' or shelter_id is not null)
);

-- Emails are unique regardless of capital letters.
create unique index staff_users_email_idx on staff_users (lower(email));

alter table shelters
    add constraint shelters_reviewed_by_fkey foreign key (reviewed_by) references staff_users (id);

-- Every capacity change, kept for analysis (e.g. how full shelters get, and when).
create table capacity_updates (
    id          bigint generated always as identity primary key,
    shelter_id  uuid not null references shelters (id),
    old_value   integer not null,
    new_value   integer not null,
    changed_by  uuid references staff_users (id),
    changed_at  timestamptz not null default now()
);

create index capacity_updates_shelter_idx on capacity_updates (shelter_id, changed_at);

-- Now that shelters exist, link the earlier tables to them.
alter table reports
    add constraint reports_accepted_by_shelter_fkey
    foreign key (accepted_by_shelter_id) references shelters (id);
alter table events
    add constraint events_shelter_fkey foreign key (shelter_id) references shelters (id);

-- Closed to Supabase's public web API, like the tables in 001.
alter table shelters enable row level security;
alter table staff_users enable row level security;
alter table capacity_updates enable row level security;
