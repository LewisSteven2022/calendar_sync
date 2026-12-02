"""Queue-driven worker runtime: schedule → claim → sync → complete."""

from __future__ import annotations

import asyncio
import traceback
from typing import Any

from calbridge.apply import run_user_sync
from calbridge.queue import JobQueue, SyncJob
from calbridge.store import Store
from calbridge.watches import ensure_google_watch, renew_due_watches


async def process_job(
    store: Store,
    queue: JobQueue,
    job: SyncJob,
    *,
    google_client_id: str,
    google_client_secret: str,
    webhook_url: str = "",
) -> dict[str, Any]:
    try:
        result = await asyncio.to_thread(
            run_user_sync,
            store,
            job.user_id,
            google_client_id,
            google_client_secret,
        )
        if result.get("skipped"):
            # Another in-process sync holds the lock; retry shortly.
            await asyncio.to_thread(
                queue.complete,
                job.id,
                ok=False,
                error="skipped: user sync already running",
                result=result,
                retry_delay_seconds=15,
            )
            return result
        await asyncio.to_thread(queue.complete, job.id, ok=True, result=result)
        # Ensure push channel after successful sync when webhook URL is configured.
        if webhook_url and job.reason in {"onboarding", "manual", "schedule", "google_push"}:
            row = await asyncio.to_thread(store.get_connection, job.user_id)
            if not row or not row.get("google_watch_channel_id") or job.reason == "onboarding":
                try:
                    await asyncio.to_thread(
                        ensure_google_watch,
                        store,
                        job.user_id,
                        google_client_id=google_client_id,
                        google_client_secret=google_client_secret,
                        webhook_url=webhook_url,
                    )
                except Exception as exc:
                    print(f"worker: ensure google watch failed for {job.user_id}: {exc}")
        return result
    except Exception as exc:
        err = str(exc)[:1000]
        print(f"worker: job {job.id} user {job.user_id} failed: {err}")
        traceback.print_exc()
        delay = min(60 * max(job.attempts, 1), 900)
        await asyncio.to_thread(
            queue.complete,
            job.id,
            ok=False,
            error=err,
            retry_delay_seconds=delay,
        )
        raise


async def queue_tick(
    store: Store,
    queue: JobQueue,
    *,
    google_client_id: str,
    google_client_secret: str,
    concurrency: int,
    enqueue_limit: int = 100,
    webhook_url: str = "",
) -> dict[str, int]:
    """One scheduler/claimer cycle suitable for ~100 users."""
    stale = await asyncio.to_thread(queue.requeue_stale, 900)
    due = await asyncio.to_thread(queue.enqueue_due_users, enqueue_limit)
    watches = 0
    if webhook_url:
        watches = await asyncio.to_thread(
            renew_due_watches,
            store,
            google_client_id=google_client_id,
            google_client_secret=google_client_secret,
            webhook_url=webhook_url,
            limit=10,
        )
    jobs = await asyncio.to_thread(queue.claim, max(concurrency, 1))
    ok = failed = skipped = 0
    if jobs:
        results = await asyncio.gather(
            *[
                process_job(
                    store,
                    queue,
                    job,
                    google_client_id=google_client_id,
                    google_client_secret=google_client_secret,
                    webhook_url=webhook_url,
                )
                for job in jobs
            ],
            return_exceptions=True,
        )
        for item in results:
            if isinstance(item, Exception):
                failed += 1
            elif isinstance(item, dict) and item.get("skipped"):
                skipped += 1
            else:
                ok += 1
    return {
        "stale_requeued": stale,
        "due_enqueued": due,
        "watches_renewed": watches,
        "claimed": len(jobs),
        "ok": ok,
        "failed": failed,
        "skipped": skipped,
    }
