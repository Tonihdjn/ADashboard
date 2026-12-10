-- ADashboard: published (shared) artifacts.
-- Run in the Supabase SQL editor. The backend reaches this table with the service role key;
-- RLS is on with no policies, so the browser cannot read it.

create table if not exists public.published_artifacts (
    id text primary key,                 -- 16 hex chars, the share-link id
    owner text,
    kind text not null,
    title text not null,
    data jsonb not null,                 -- the full artifact (kind, title, payload)
    created_at timestamptz not null default now(),
    expires_at timestamptz,              -- null = never expires
    view_count integer not null default 0,
    last_viewed_at timestamptz
);

create index if not exists published_artifacts_owner_idx
    on public.published_artifacts (owner, created_at desc);

alter table public.published_artifacts enable row level security;

-- Which chat card a link was published from: '<session_id>:<turn>:<kind>' (null = published elsewhere).
alter table public.published_artifacts add column if not exists source_id text;
create index if not exists published_artifacts_source_idx on public.published_artifacts (owner, source_id);

-- Optional cap on how many times a link may be opened (null = no cap).
alter table public.published_artifacts add column if not exists max_views integer;
