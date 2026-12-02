"""Queue loop honors QUEUE_POLL_SECONDS."""

from unittest.mock import AsyncMock, patch

import pytest


@pytest.mark.asyncio
async def test_loop_sleeps_queue_poll_interval():
    from calbridge import api as api_mod

    settings = api_mod.settings
    with (
        patch.object(settings, "queue_poll_seconds", 15),
        patch.object(settings, "sync_concurrency", 4),
        patch.object(api_mod, "_store") as store_factory,
        patch.object(api_mod, "_queue"),
        patch("calbridge.api.queue_tick", new_callable=AsyncMock) as tick,
        patch.object(api_mod.asyncio, "sleep", new_callable=AsyncMock) as sleep,
    ):
        store_factory.return_value = object()
        tick.return_value = {"claimed": 0}

        class Stop(Exception):
            pass

        async def _stop(_seconds: float):
            raise Stop()

        sleep.side_effect = _stop
        with pytest.raises(Stop):
            await api_mod._loop()
        sleep.assert_awaited_once_with(15)


@pytest.mark.asyncio
async def test_loop_poll_floor_is_5_seconds():
    from calbridge import api as api_mod

    settings = api_mod.settings
    with (
        patch.object(settings, "queue_poll_seconds", 1),
        patch.object(settings, "sync_concurrency", 2),
        patch.object(api_mod, "_store"),
        patch.object(api_mod, "_queue"),
        patch("calbridge.api.queue_tick", new_callable=AsyncMock, return_value={}),
        patch.object(api_mod.asyncio, "sleep", new_callable=AsyncMock) as sleep,
    ):

        class Stop(Exception):
            pass

        async def _stop(seconds: float):
            assert seconds == 5
            raise Stop()

        sleep.side_effect = _stop
        with pytest.raises(Stop):
            await api_mod._loop()
