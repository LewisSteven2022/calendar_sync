# Daybridge production architecture (target: 100 users)

## Goals
- Reliable sync for ~100 active users
- Work driven by **jobs + push**, not one global poll loop
- One bad user/event cannot stall everyone
- Cost stays roughly tens of USD/month on Fly + Supabase + Vercel

## Design

```
[Web / Onboarding] --enqueue--> [sync_jobs in Supabase]
[Google Push webhook] --enqueue-->       |
[Scheduler tick every 60s] --enqueue due users-->
                                         v
                         [Fly workers x2 claim jobs]
                                         |
                         [run_user_sync per user + lock]
```

### Components
1. **`sync_jobs` table** — durable queue (`pending|running|done|failed`), unique active job per user+reason.
2. **Claim RPC** — `claim_sync_jobs(limit, worker_id)` using `FOR UPDATE SKIP LOCKED`.
3. **Worker runtime** — replaces “sync all users every N minutes” with:
   - scheduler: enqueue users whose `next_sync_at <= now()`
   - claimer: pull up to `SYNC_CONCURRENCY` jobs
   - executor: `run_user_sync` in threads, complete/fail job, set `next_sync_at`
4. **Google Calendar push** — watch primary calendar; webhook enqueues `reason=google_push`.
5. **Fallback poll** — each active user scheduled every 5 minutes via `next_sync_at` (covers iCloud; Google push is acceleration).
6. **Per-user lock** — in-process lock + DB job uniqueness so concurrent claims don’t double-write.
7. **Capacity** — 2× `shared-cpu-1x` 512MB–1GB in `lhr`, concurrency ~4–8 total ⇒ 100 users / 5 min is comfortable if jobs average <20s.

### Non-goals for this migration
- Full CalDAV push (not reliably available)
- Multi-region active-active
- Separate Redis (Postgres queue is enough at 100 users)
