"""Unit tests for Google Calendar push watch helpers (no network)."""

from unittest.mock import MagicMock

from calbridge import google_cal


def _mock_service(monkeypatch) -> MagicMock:
    service = MagicMock()
    monkeypatch.setattr(google_cal, "_service", lambda *args, **kwargs: service)
    return service


def test_watch_primary_calls_events_watch(monkeypatch):
    service = _mock_service(monkeypatch)
    service.events().watch().execute.return_value = {
        "id": "chan-1",
        "resourceId": "res-1",
        "expiration": "1735689600000",
        "kind": "api#channel",
    }

    result = google_cal.watch_primary(
        "refresh",
        "cid",
        "csecret",
        webhook_url="https://example.com/hooks/google",
        channel_id="chan-1",
        token="secret-token",
    )

    service.events().watch.assert_called_with(
        calendarId="primary",
        body={
            "id": "chan-1",
            "type": "webhook",
            "address": "https://example.com/hooks/google",
            "token": "secret-token",
        },
    )
    assert result == {
        "id": "chan-1",
        "resourceId": "res-1",
        "expiration": "1735689600000",
    }


def test_watch_primary_omits_token_when_none(monkeypatch):
    service = _mock_service(monkeypatch)
    service.events().watch().execute.return_value = {
        "id": "chan-2",
        "resourceId": "res-2",
        "expiration": "1735689600000",
    }

    google_cal.watch_primary(
        "refresh",
        "cid",
        "csecret",
        webhook_url="https://example.com/hooks/google",
        channel_id="chan-2",
    )

    body = service.events().watch.call_args.kwargs["body"]
    assert "token" not in body
    assert body["type"] == "webhook"
    assert body["address"] == "https://example.com/hooks/google"
    assert body["id"] == "chan-2"


def test_stop_channel_calls_channels_stop(monkeypatch):
    service = _mock_service(monkeypatch)

    google_cal.stop_channel(
        "refresh",
        "cid",
        "csecret",
        channel_id="chan-1",
        resource_id="res-1",
    )

    service.channels().stop.assert_called_with(
        body={"id": "chan-1", "resourceId": "res-1"},
    )
    service.channels().stop().execute.assert_called_once()
