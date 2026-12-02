"""Stress-ish unit simulation for ~100 users on the queue runtime."""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

import pytest

from calbridge.queue import SyncJob
from calbridge.runtime import queue_tick


@pytest.mark.asyncio
async def test_hundred_users_claimed_in_batches():
    """Simulate 100 due users with concurrency=8; ensure all jobs complete across ticks."""
    pending = [f"u{i}" for i in range(100)]
    completed: list[str] = []

    class FakeQueue:
        def __init__(self):
            self.worker_id = "stress"

        def requeue_stale(self, *_a, **_k):
            return 0

        def enqueue_due_users(self, limit=100):
            return min(limit, len(pending))

        def claim(self, limit: int):
            batch = pending[:limit]
            del pending[:limit]
            return [
                SyncJob(
                    id=f"j-{uid}",
                    user_id=uid,
                    reason="schedule",
                    status="running",
                    attempts=1,
                    max_attempts=5,
                    priority=100,
                )
                for uid in batch
            ]

        def complete(self, job_id, *, ok, error=None, result=None, retry_delay_seconds=60):
            if ok:
                completed.append(job_id)

    queue = FakeQueue()
    store = MagicMock()

    async def _fake_process(store, queue, job, **_kwargs):
        queue.complete(job.id, ok=True, result={"actions": 0})
        await asyncio.sleep(0)
        return {"actions": 0, "skipped": False}

    import calbridge.runtime as runtime

    original = runtime.process_job
    runtime.process_job = _fake_process  # type: ignore[assignment]
    try:
        ticks = 0
        while pending and ticks < 30:
            await queue_tick(
                store,
                queue,
                google_client_id="id",
                google_client_secret="sec",
                concurrency=8,
            )
            ticks += 1
    finally:
        runtime.process_job = original  # type: ignore[assignment]

    assert not pending
    assert len(completed) == 100
    assert ticks <= 13  # 100/8 = 12.5 → 13 ticks
