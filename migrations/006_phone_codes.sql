-- 006: One-time codes that check a reporter really owns the phone number they typed.

-- One row per code sent. Only hashes are stored: the phone number as a keyed hash
-- (like the rate limits), and the code hashed together with that phone hash.
create table phone_codes (
    id           bigint generated always as identity primary key,
    phone_hash   text not null,
    code_hash    text not null,
    created_at   timestamptz not null default now(),
    expires_at   timestamptz not null,
    attempts     smallint not null default 0,      -- wrong guesses; the code dies after 5
    verified_at  timestamptz                       -- when the right code was entered
);

create index phone_codes_phone_idx on phone_codes (phone_hash, created_at desc);

alter table phone_codes enable row level security;

-- The app counts attempts and marks codes as used, so it may update (but never delete).
grant select, insert, update on phone_codes to stray_app;
grant usage on all sequences in schema public to stray_app;
create policy app_access on phone_codes for all to stray_app using (true) with check (true);
