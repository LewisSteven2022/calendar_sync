-- Daybridge POC schema. Apply in the Supabase SQL editor or via CLI.
-- Encrypted token columns are not granted to the browser role.

create extension if not exists pgcrypto;

create table if not exists public.connections (
  user_id uuid primary key references auth.users (id) on delete cascade,
  icloud_apple_id text,
  icloud_password_enc text,
  google_refresh_token_enc text,
  google_email text,
  default_calendar_href text,
  status text not null default 'onboarding'
    check (status in ('onboarding', 'active', 'paused', 'error')),
  last_error text,
  last_sync_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.calendars (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users (id) on delete cascade,
  href text not null,
  display_name text not null,
  writable boolean not null default false,
  enabled boolean not null default true,
  is_default boolean not null default false,
  created_at timestamptz not null default now(),
  unique (user_id, href)
);

create table if not exists public.event_map (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users (id) on delete cascade,
  apple_uid text not null,
  apple_calendar_href text not null,
  google_event_id text not null,
  apple_etag text,
  google_etag text,
  origin text not null check (origin in ('apple', 'google')),
  generation integer not null default 1,
  apple_updated timestamptz,
  google_updated timestamptz,
  last_written_hash text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (user_id, apple_uid, apple_calendar_href)
);

create table if not exists public.tombstones (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users (id) on delete cascade,
  apple_uid text,
  google_event_id text,
  created_at timestamptz not null default now()
);

create table if not exists public.sync_state (
  user_id uuid primary key references auth.users (id) on delete cascade,
  google_sync_token text,
  icloud_sync jsonb not null default '{}'::jsonb,
  updated_at timestamptz not null default now()
);

create or replace function public.connection_status_for_user()
returns table (
  user_id uuid,
  icloud_apple_id text,
  google_email text,
  default_calendar_href text,
  status text,
  last_error text,
  last_sync_at timestamptz,
  created_at timestamptz,
  icloud_connected boolean,
  google_connected boolean
)
language sql
stable
security definer
set search_path = public
as $$
  select
    c.user_id,
    c.icloud_apple_id,
    c.google_email,
    c.default_calendar_href,
    c.status,
    c.last_error,
    c.last_sync_at,
    c.created_at,
    (c.icloud_password_enc is not null) as icloud_connected,
    (c.google_refresh_token_enc is not null) as google_connected
  from public.connections c
  where c.user_id = (select auth.uid());
$$;

revoke all on function public.connection_status_for_user() from public;
grant execute on function public.connection_status_for_user() to authenticated;

create or replace view public.connection_status
  with (security_invoker = true)
as
select * from public.connection_status_for_user();

alter table public.connections enable row level security;
alter table public.calendars enable row level security;
alter table public.event_map enable row level security;
alter table public.tombstones enable row level security;
alter table public.sync_state enable row level security;

revoke all on public.connections from anon, authenticated;
revoke all on public.tombstones from anon, authenticated;
revoke all on public.sync_state from anon, authenticated;
revoke all on public.event_map from anon, authenticated;

grant select on public.connection_status to authenticated;
grant select, update on public.calendars to authenticated;

create policy "calendars_select_own"
  on public.calendars for select
  to authenticated
  using ((select auth.uid()) = user_id);

create policy "calendars_update_own"
  on public.calendars for update
  to authenticated
  using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);
