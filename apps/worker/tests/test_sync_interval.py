"""Background loop should honor SYNC_INTERVAL_SECONDS (default 30 minutes)."""

from unittest.mock import AsyncMock, patch

import pytest


@pytest.mark.asyncio
async def test_loop_sleeps_configured_interval():
    from calbridge import api as api_mod

    settings = api_mod.settings
    with (
        patch.object(settings, "sync_interval_seconds", 1800),
        patch.object(api_mod, "_store") as store_factory,
        patch.object(api_mod.asyncio, "sleep", new_callable=AsyncMock) as sleep,
        patch.object(api_mod, "run_user_sync"),
    ):
        store_factory.return_value.active_user_ids.return_value = []

        async def _stop_after_first_sleep(seconds: float):
            assert seconds == 1800
            raise asyncio_stop()

        class asyncio_stop(Exception):
            pass

        sleep.side_effect = _stop_after_first_sleep
        with pytest.raises(asyncio_stop):
            await api_mod._loop()
        sleep.assert_awaited_once_with(1800)


@pytest.mark.asyncio
async def test_loop_interval_floor_is_60_seconds():
    from calbridge import api as api_mod

    settings = api_mod.settings
    with (
        patch.object(settings, "sync_interval_seconds", 5),
        patch.object(api_mod, "_store") as store_factory,
        patch.object(api_mod.asyncio, "sleep", new_callable=AsyncMock) as sleep,
        patch.object(api_mod, "run_user_sync"),
    ):
        store_factory.return_value.active_user_ids.return_value = []

        class asyncio_stop(Exception):
            pass

        async def _stop_after_first_sleep(seconds: float):
            assert seconds == 60
            raise asyncio_stop()

        sleep.side_effect = _stop_after_first_sleep
        with pytest.raises(asyncio_stop):
            await api_mod._loop()
        sleep.assert_awaited_once_with(60)
