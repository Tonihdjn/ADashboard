-- ADashboard: artifacts of chat answers (dashboards, SOP sources, records), one row per turn.
-- Written when an answer finishes, so the Artifacts page reads one small table instead of
-- replaying every conversation from the LangGraph checkpoint.
-- Run in the Supabase SQL editor. The backend uses the service role key; RLS is on with no policies.

create table if not exists public.chat_artifacts (
    id text primary key,                 -- '<session_id>:<turn>'
    user_id text not null,
    session_id text not null,
    turn integer not null,
    question text not null default '',
    mode text,
    cards jsonb not null default '[]'::jsonb,    -- [{kind, title, subtitle}] shown on the page
    payload jsonb not null,                      -- the full artifacts list, loaded when a card opens
    updated_at timestamptz not null default now()
);

create index if not exists chat_artifacts_user_idx on public.chat_artifacts (user_id, updated_at desc);

alter table public.chat_artifacts enable row level security;
