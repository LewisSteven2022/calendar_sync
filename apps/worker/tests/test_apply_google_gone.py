from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

from googleapiclient.errors import HttpError

from calbridge.apply import apply_actions
from calbridge.mapper import event_hash
from calbridge.models import EventMapping, NormalizedEvent, SyncAction


NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
CAL = "https://caldav.example/personal/"


def _event() -> NormalizedEvent:
    return NormalizedEvent(
        uid="uid-1",
        calendar_href=CAL,
        summary="Dentist",
        description="",
        location="",
        start=NOW,
        end=NOW,
        all_day=False,
        rrule=None,
        etag='"apple-2"',
        updated=NOW,
        origin="apple",
        writable=True,
    )


def _mapping() -> EventMapping:
    return EventMapping(
        apple_uid="uid-1",
        apple_calendar_href=CAL,
        google_event_id="pr8mp6j6843t813195ouf16u6g_20120101",
        apple_etag='"apple-1"',
        google_etag='"google-1"',
        origin="apple",
        generation=1,
        last_written_hash="stale",
    )


def _http_gone(status: int = 410) -> HttpError:
    resp = SimpleNamespace(status=status, reason="Gone")
    return HttpError(resp, b'{"error":{"message":"Resource has been deleted"}}')


def test_is_resource_gone_detects_410_and_404():
    from calbridge.google_cal import is_resource_gone

    assert is_resource_gone(_http_gone(410)) is True
    assert is_resource_gone(_http_gone(404)) is True
    assert is_resource_gone(_http_gone(500)) is False
    assert is_resource_gone(RuntimeError("nope")) is False


def test_update_google_tombstones_when_mapped_event_was_deleted(monkeypatch):
    event = _event()
    mapping = _mapping()
    store = MagicMock()
    calls: list[str] = []

    def update_event(*_args, **_kwargs):
        calls.append("update")
        raise _http_gone(410)

    def create_event(*_args, **_kwargs):
        calls.append("create")
        return {"id": "g-new", "etag": '"g-new"'}

    monkeypatch.setattr("calbridge.google_cal.update_event", update_event)
    monkeypatch.setattr("calbridge.google_cal.create_event", create_event)

    apply_actions(
        store,
        "user-1",
        [SyncAction(type="update_google", event=event, mapping=mapping, reason="apple_changed")],
        apple_id="a",
        app_password="p",
        google_refresh="r",
        google_client_id="cid",
        google_client_secret="sec",
    )

    assert calls == ["update"]
    store.add_tombstone.assert_called_once()
    store.delete_mapping.assert_called_once_with("user-1", "uid-1", CAL)
    store.upsert_mapping.assert_not_called()
    store.mark_sync.assert_called_with("user-1")


def test_delete_google_ignores_410_and_drops_mapping(monkeypatch):
    mapping = _mapping()
    store = MagicMock()

    def delete_event(*_args, **_kwargs):
        raise _http_gone(410)

    monkeypatch.setattr("calbridge.google_cal.delete_event", delete_event)

    apply_actions(
        store,
        "user-1",
        [
            SyncAction(
                type="delete_google",
                event=None,
                mapping=mapping,
                reason="apple_deleted",
                extra={"google_event_id": mapping.google_event_id},
            )
        ],
        apple_id="a",
        app_password="p",
        google_refresh="r",
        google_client_id="cid",
        google_client_secret="sec",
    )

    store.delete_mapping.assert_called_once_with("user-1", "uid-1", CAL)
    store.mark_sync.assert_called_with("user-1")
