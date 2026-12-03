"""Google push webhook should debounce right after a sync."""

import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient


async def _noop_loop() -> None:
    await asyncio.Event().wait()


def test_google_push_debounced_after_recent_sync():
    from calbridge import api as api_mod

    store = MagicMock()
    store.find_user_by_google_channel.return_value = "u1"
    store.get_connection.return_value = {
        "status": "active",
        "last_sync_at": datetime.now(timezone.utc).isoformat(),
    }
    with (
        patch.object(api_mod, "_loop", _noop_loop),
        patch.object(api_mod, "_store", return_value=store),
        patch.object(api_mod, "_queue") as queue_factory,
        TestClient(api_mod.app) as client,
    ):
        response = client.post(
            "/google/push",
            headers={
                "X-Goog-Channel-ID": "ch-1",
                "X-Goog-Resource-State": "exists",
            },
        )
    assert response.status_code == 200
    assert response.json()["status"] == "debounced"
    queue_factory.return_value.enqueue.assert_not_called()


def test_google_push_queues_when_sync_is_stale():
    from calbridge import api as api_mod

    store = MagicMock()
    store.find_user_by_google_channel.return_value = "u1"
    store.get_connection.return_value = {
        "status": "active",
        "last_sync_at": (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat(),
    }
    queue = MagicMock()
    queue.enqueue.return_value = "job-1"
    with (
        patch.object(api_mod, "_loop", _noop_loop),
        patch.object(api_mod, "_store", return_value=store),
        patch.object(api_mod, "_queue", return_value=queue),
        TestClient(api_mod.app) as client,
    ):
        response = client.post(
            "/google/push",
            headers={
                "X-Goog-Channel-ID": "ch-1",
                "X-Goog-Resource-State": "exists",
            },
        )
    assert response.status_code == 200
    assert response.json() == {"status": "queued", "job_id": "job-1"}
