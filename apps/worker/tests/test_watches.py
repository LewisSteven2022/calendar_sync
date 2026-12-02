"""Google watch ensure/renew helpers."""

from unittest.mock import MagicMock, patch

from calbridge.watches import ensure_google_watch, renew_due_watches


def test_ensure_google_watch_persists_channel():
    store = MagicMock()
    store.google_refresh_token.return_value = "refresh"
    store.get_connection.return_value = {
        "google_watch_channel_id": "old",
        "google_watch_resource_id": "res-old",
    }
    with (
        patch("calbridge.watches.google_cal.stop_channel") as stop,
        patch(
            "calbridge.watches.google_cal.watch_primary",
            return_value={"id": "new", "resourceId": "res-new", "expiration": "1730000000000"},
        ) as watch,
    ):
        channel = ensure_google_watch(
            store,
            "u1",
            google_client_id="cid",
            google_client_secret="sec",
            webhook_url="https://daybridge-worker.fly.dev",
        )
    assert channel["id"] == "new"
    stop.assert_called_once()
    watch.assert_called_once()
    assert watch.call_args.kwargs["webhook_url"].endswith("/google/push")
    store.save_google_watch.assert_called_once()


def test_renew_due_watches_skips_without_webhook():
    store = MagicMock()
    assert renew_due_watches(store, google_client_id="a", google_client_secret="b", webhook_url="") == 0
    store.users_needing_watch_renewal.assert_not_called()
