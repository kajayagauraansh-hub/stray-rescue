-- 007: Keep report photos in the database instead of on the server's disk.
-- Hosting services like Render wipe the disk when the app restarts, which would lose
-- photos. Photos are already shrunk to about 100-300 KB, so the database copes fine.
-- (A big public launch should move them to object storage such as Supabase Storage.)

create table photos (
    name        text primary key,          -- the random file name kept in reports.photo_path
    data        bytea not null,            -- the cleaned JPEG
    created_at  timestamptz not null default now()
);

alter table photos enable row level security;

-- Photos are saved once and only read afterwards.
grant select, insert on photos to stray_app;
create policy app_access on photos for all to stray_app using (true) with check (true);
