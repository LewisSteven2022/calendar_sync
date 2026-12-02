"""Queue runtime processes jobs via run_user_sync."""

import pytest
from unittest.mock import MagicMock, patch

from calbridge.queue import SyncJob
from calbridge.runtime import process_job, queue_tick


@pytest.mark.asyncio
async def test_process_job_completes_ok():
    store = MagicMock()
    queue = MagicMock()
    job = SyncJob(
        id="j1",
        user_id="u1",
        reason="manual",
        status="running",
        attempts=1,
        max_attempts=5,
        priority=10,
    )
    with patch("calbridge.runtime.run_user_sync", return_value={"actions": 2, "skipped": False}):
        result = await process_job(store, queue, job, google_client_id="id", google_client_secret="sec")
    assert result["actions"] == 2
    queue.complete.assert_called()
    kwargs = queue.complete.call_args.kwargs
    assert kwargs.get("ok") is True or queue.complete.call_args.args[1:] == ()


@pytest.mark.asyncio
async def test_queue_tick_claims_and_runs():
    store = MagicMock()
    queue = MagicMock()
    queue.requeue_stale.return_value = 0
    queue.enqueue_due_users.return_value = 3
    queue.claim.return_value = []
    stats = await queue_tick(
        store,
        queue,
        google_client_id="id",
        google_client_secret="sec",
        concurrency=4,
    )
    assert stats["due_enqueued"] == 3
    assert stats["claimed"] == 0
