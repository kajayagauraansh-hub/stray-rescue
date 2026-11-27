-- 005: Alerting shelters, their responses, and escalation.

-- When the report last moved to a new search radius, and whether it ran out of
-- radii and needs an admin to find help by phone.
alter table reports
    add column last_escalated_at timestamptz,
    add column needs_admin boolean not null default false;

create index reports_open_idx on reports (status, last_escalated_at)
    where status in ('new', 'notified');

-- One row per shelter alerted about a report. Everything known at the moment
-- of alerting is kept, so we can later learn which alerts led to rescues.
create table notifications (
    id                bigint generated always as identity primary key,
    report_id         uuid not null references reports (id),
    shelter_id        uuid not null references shelters (id),
    escalation_level  smallint not null,          -- 0 = first radius, 1 = second, ...
    radius_km         numeric(5, 1) not null,
    distance_m        integer not null,
    rank              smallint not null,          -- 1 = alerted first in this batch
    capacity_at_send  integer not null,
    score_at_send     smallint not null,
    channel           text not null default 'email',
    -- Outbox: 'queued' until the email job sends it ('logged' = printed, no email set up).
    delivery_status   text not null default 'queued'
                          check (delivery_status in ('queued', 'sent', 'logged', 'failed')),
    created_at        timestamptz not null default now(),
    sent_at           timestamptz,
    response          text not null default 'pending'
                          check (response in ('pending', 'accepted', 'declined', 'false_report', 'superseded')),
    decline_reason    text,
    responded_at      timestamptz,
    unique (report_id, shelter_id)                -- each shelter is alerted once per report
);

create index notifications_shelter_idx on notifications (shelter_id, response);
create index notifications_outbox_idx on notifications (delivery_status) where delivery_status = 'queued';

alter table notifications enable row level security;

-- The app records responses, so it may update rows here (but never delete them).
grant select, insert, update on notifications to stray_app;
grant usage on all sequences in schema public to stray_app;
create policy app_access on notifications for all to stray_app using (true) with check (true);
