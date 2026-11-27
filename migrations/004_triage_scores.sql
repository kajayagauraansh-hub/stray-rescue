-- 004: Triage scores. A new row each time a report is scored, so the history
-- (and which rules version produced each score) is kept for later analysis.

create table triage_scores (
    id             bigint generated always as identity primary key,
    report_id      uuid not null references reports (id),
    score          smallint not null check (score between 0 and 100),
    level          text not null check (level in ('critical', 'urgent', 'moderate', 'low')),
    reasons        jsonb not null,      -- e.g. [{"label": "Injured", "points": 40}, ...]
    rules_version  text not null,
    computed_at    timestamptz not null default now()
);

create index triage_scores_report_idx on triage_scores (report_id, computed_at desc);

alter table triage_scores enable row level security;

-- Append-only for the app, like the event log.
grant select, insert on triage_scores to stray_app;
grant usage on all sequences in schema public to stray_app;
create policy app_access on triage_scores for all to stray_app using (true) with check (true);
