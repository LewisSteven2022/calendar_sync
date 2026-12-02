import asyncio
from unittest.mock import patch

from fastapi.testclient import TestClient


async def _noop_loop() -> None:
    await asyncio.Event().wait()


def test_health_ok():
    from calbridge import api as api_mod

    with (
        patch.object(api_mod, "_loop", _noop_loop),
        TestClient(api_mod.app) as client,
    ):
        response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] == "true"
    assert body.get("mode") == "queue"


def test_lifespan_starts_sync_loop():
    from calbridge import api as api_mod

    with (
        patch.object(api_mod, "_loop", _noop_loop),
        patch.object(api_mod.asyncio, "create_task", wraps=api_mod.asyncio.create_task) as create_task,
        TestClient(api_mod.app) as client,
    ):
        assert client.get("/health").status_code == 200
        assert create_task.called
