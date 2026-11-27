-- 003: A limited database login for the app, instead of the all-powerful "postgres" account.
--
-- The role itself (with its password) is created separately, so no password is
-- stored in this repo:
--     create role stray_app login password '<SCRAM verifier>';
-- This file grants it exactly what the app needs.

grant usage on schema public to stray_app;
grant usage on schema extensions to stray_app;   -- PostGIS functions live here

grant select, insert, update on reports, shelters, staff_users, rate_limit_hits to stray_app;
grant delete on rate_limit_hits to stray_app;     -- old counters can be cleaned up

-- The event log and capacity history are append-only for the app: it can add
-- rows but never change or delete them, so the training data can't be rewritten.
grant select, insert on events, capacity_updates to stray_app;
grant usage on all sequences in schema public to stray_app;

-- Row-level security is on for every table. These policies let the app's own
-- role use them, while Supabase's public web API roles still get nothing.
create policy app_access on reports          for all to stray_app using (true) with check (true);
create policy app_access on shelters         for all to stray_app using (true) with check (true);
create policy app_access on staff_users      for all to stray_app using (true) with check (true);
create policy app_access on rate_limit_hits  for all to stray_app using (true) with check (true);
create policy app_access on events           for all to stray_app using (true) with check (true);
create policy app_access on capacity_updates for all to stray_app using (true) with check (true);
