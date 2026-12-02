"""Unit tests for JobQueue helpers (mocked Supabase client)."""

from datetime import datetime, timezone
from unittest.mock import MagicMock

from calbridge.queue import JobQueue, SyncJob


def test_enqueue_calls_rpc_and_returns_id():
    client = MagicMock()
    client.rpc.return_value.execute.return_value.data = "job-123"
    queue = JobQueue(client, worker_id="w1")
    job_id = queue.enqueue("user-1", reason="manual", priority=10)
    assert job_id == "job-123"
    client.rpc.assert_called_once()
    args, kwargs = client.rpc.call_args
    assert args[0] == "enqueue_sync_job"
    params = args[1] if len(args) > 1 else kwargs
    assert params["p_user_id"] == "user-1"


def test_claim_maps_rows():
    client = MagicMock()
    client.rpc.return_value.execute.return_value.data = [
        {
            "id": "j1",
            "user_id": "u1",
            "reason": "schedule",
            "status": "running",
            "attempts": 1,
            "max_attempts": 5,
            "priority": 100,
        }
    ]
    queue = JobQueue(client, worker_id="w1")
    jobs = queue.claim(4)
    assert len(jobs) == 1
    assert isinstance(jobs[0], SyncJob)
    assert jobs[0].id == "j1"
    assert jobs[0].user_id == "u1"


def test_enqueue_due_users_selects_active():
    client = MagicMock()
    due = MagicMock()
    due.execute.return_value.data = [{"user_id": "u1"}, {"user_id": "u2"}]
    client.table.return_value.select.return_value.eq.return_value.or_.return_value.limit.return_value = due
    client.rpc.return_value.execute.return_value.data = "job"
    queue = JobQueue(client, worker_id="w1")
    count = queue.enqueue_due_users(limit=10)
    assert count == 2
