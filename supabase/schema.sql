-- Proofline: run once in Supabase → SQL Editor → New query → Run.
-- One row per validation run; the whole run is one JSON document.

create table if not exists public.runs (
  id          text primary key,
  workspace   text not null,
  created_at  double precision not null,
  updated_at  double precision not null,
  status      text not null,
  demo        boolean not null default false,
  lease_until double precision,          -- which request is working on the run, until when
  doc         jsonb not null
);

create index if not exists runs_workspace_created on public.runs (workspace, created_at desc);

-- Row level security on, with no policies: the public anon key can read nothing.
-- Only the server, using the secret (service_role) key, can read and write.
alter table public.runs enable row level security;
