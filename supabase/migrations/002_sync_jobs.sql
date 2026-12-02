-- Production sync queue for ~100 users.
-- Workers claim jobs with FOR UPDATE SKIP LOCKED so multiple Fly machines can share work.

alter table public.connections
  add column if not exists next_sync_at timestamptz,
  add column if not exists sync_interval_seconds integer not null default 300,
  add column if not exists google_watch_channel_id text,
  add column if not exists google_watch_resource_id text,
  add column if not exists google_watch_expires_at timestamptz;

create index if not exists connections_due_sync_idx
  on public.connections (next_sync_at)
  where status = 'active';

create table if not exists public.sync_jobs (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users (id) on delete cascade,
  reason text not null default 'schedule'
    check (reason in ('schedule', 'manual', 'google_push', 'onboarding', 'retry')),
  status text not null default 'pending'
    check (status in ('pending', 'running', 'done', 'failed', 'cancelled')),
  priority integer not null default 100,
  attempts integer not null default 0,
  max_attempts integer not null default 5,
  available_at timestamptz not null default now(),
  claimed_at timestamptz,
  claimed_by text,
  started_at timestamptz,
  finished_at timestamptz,
  last_error text,
  result jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- At most one active (pending/running) job per user.
create unique index if not exists sync_jobs_one_active_per_user
  on public.sync_jobs (user_id)
  where status in ('pending', 'running');

create index if not exists sync_jobs_claim_idx
  on public.sync_jobs (status, available_at, priority, created_at);

alter table public.sync_jobs enable row level security;
revoke all on public.sync_jobs from anon, authenticated;

create or replace function public.enqueue_sync_job(
  p_user_id uuid,
  p_reason text default 'schedule',
  p_priority integer default 100,
  p_available_at timestamptz default now()
) returns uuid
language plpgsql
security definer
set search_path = public
as $$
declare
  existing_id uuid;
  new_id uuid;
begin
  if p_reason not in ('schedule', 'manual', 'google_push', 'onboarding', 'retry') then
    raise exception 'invalid sync job reason: %', p_reason;
  end if;

  select id into existing_id
  from public.sync_jobs
  where user_id = p_user_id
    and status in ('pending', 'running')
  limit 1;

  if existing_id is not null then
    update public.sync_jobs
    set
      priority = least(priority, p_priority),
      available_at = least(available_at, p_available_at),
      reason = case
        when p_reason in ('manual', 'onboarding', 'google_push') then p_reason
        else reason
      end,
      updated_at = now()
    where id = existing_id;
    return existing_id;
  end if;

  insert into public.sync_jobs (user_id, reason, priority, available_at)
  values (p_user_id, p_reason, p_priority, p_available_at)
  returning id into new_id;
  return new_id;
end;
$$;

create or replace function public.claim_sync_jobs(
  p_limit integer,
  p_worker_id text
) returns setof public.sync_jobs
language plpgsql
security definer
set search_path = public
as $$
begin
  return query
  with picked as (
    select j.id
    from public.sync_jobs j
    where j.status = 'pending'
      and j.available_at <= now()
    order by j.priority asc, j.created_at asc
    for update skip locked
    limit greatest(p_limit, 0)
  ), updated as (
    update public.sync_jobs j
    set
      status = 'running',
      claimed_at = now(),
      claimed_by = p_worker_id,
      started_at = now(),
      attempts = j.attempts + 1,
      updated_at = now()
    from picked
    where j.id = picked.id
    returning j.*
  )
  select * from updated;
end;
$$;

create or replace function public.complete_sync_job(
  p_job_id uuid,
  p_ok boolean,
  p_error text default null,
  p_result jsonb default null,
  p_retry_delay_seconds integer default 60
) returns void
language plpgsql
security definer
set search_path = public
as $$
declare
  job public.sync_jobs%rowtype;
  interval_seconds integer;
begin
  select * into job from public.sync_jobs where id = p_job_id for update;
  if not found then
    return;
  end if;

  if p_ok then
    update public.sync_jobs
    set
      status = 'done',
      finished_at = now(),
      last_error = null,
      result = p_result,
      updated_at = now()
    where id = p_job_id;

    select coalesce(sync_interval_seconds, 300) into interval_seconds
    from public.connections
    where user_id = job.user_id;

    update public.connections
    set
      status = 'active',
      last_error = null,
      last_sync_at = now(),
      next_sync_at = now() + make_interval(secs => greatest(coalesce(interval_seconds, 300), 60)),
      updated_at = now()
    where user_id = job.user_id;
  else
    if job.attempts >= job.max_attempts then
      update public.sync_jobs
      set
        status = 'failed',
        finished_at = now(),
        last_error = p_error,
        result = p_result,
        updated_at = now()
      where id = p_job_id;

      update public.connections
      set
        status = 'error',
        last_error = p_error,
        updated_at = now()
      where user_id = job.user_id;
    else
      update public.sync_jobs
      set
        status = 'pending',
        available_at = now() + make_interval(secs => greatest(p_retry_delay_seconds, 5)),
        claimed_at = null,
        claimed_by = null,
        started_at = null,
        last_error = p_error,
        updated_at = now()
      where id = p_job_id;
    end if;
  end if;
end;
$$;

create or replace function public.requeue_stale_sync_jobs(
  p_stale_after_seconds integer default 900
) returns integer
language plpgsql
security definer
set search_path = public
as $$
declare
  n integer;
begin
  with updated as (
    update public.sync_jobs
    set
      status = 'pending',
      available_at = now(),
      claimed_at = null,
      claimed_by = null,
      started_at = null,
      updated_at = now(),
      last_error = coalesce(last_error, 'requeued: stale running job')
    where status = 'running'
      and claimed_at < now() - make_interval(secs => greatest(p_stale_after_seconds, 60))
    returning 1
  )
  select count(*) into n from updated;
  return coalesce(n, 0);
end;
$$;

revoke all on function public.enqueue_sync_job(uuid, text, integer, timestamptz) from public;
revoke all on function public.claim_sync_jobs(integer, text) from public;
revoke all on function public.complete_sync_job(uuid, boolean, text, jsonb, integer) from public;
revoke all on function public.requeue_stale_sync_jobs(integer) from public;
