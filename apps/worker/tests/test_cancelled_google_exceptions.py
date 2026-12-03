"""Cancelled Google recurring exceptions must not seed blank Apple events."""

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

from googleapiclient.errors import HttpError

from calbridge.apply import apply_actions
from calbridge.engine import reconcile
from calbridge.google_cal import is_importable_google_item
from calbridge.mapper import google_to_normalized
from calbridge.models import EventMapping, NormalizedEvent, SyncAction

CAL = "https://caldav.example/personal/"
NOW = datetime(2026, 12, 3, 11, 53, 46, tzinfo=timezone.utc)


def _cancelled_exception_item() -> dict:
    # Real Google list() payload for a deleted recurring instance:
    # status=cancelled, no start/end, only originalStartTime.
    return {
        "id": "nfn2ucraq6qfmjjbkrar0nffmk_20261205",
        "status": "cancelled",
        "summary": None,
        "start": None,
        "end": None,
        "recurringEventId": "nfn2ucraq6qfmjjbkrar0nffmk",
        "originalStartTime": {"date": "2026-12-05"},
        "etag": '"3592499437052398"',
        "updated": "2026-12-02T22:10:24.403Z",
    }


def test_cancelled_exception_is_not_importable():
    assert is_importable_google_item(_cancelled_exception_item()) is False


def test_confirmed_event_with_start_is_importable():
    assert (
        is_importable_google_item(
            {
                "id": "abc",
                "status": "confirmed",
                "start": {"dateTime": "2026-12-03T11:00:00Z"},
                "end": {"dateTime": "2026-12-03T12:00:00Z"},
            }
        )
        is True
    )


def test_google_to_normalized_does_not_invent_now_for_missing_start():
    item = _cancelled_exception_item()
    # Defence in depth: even if a cancelled stub slips through, do not invent now/now.
    event = google_to_normalized(item, "primary")
    assert event is None


def test_reconcile_skips_create_apple_when_google_event_missing():
    # If list filtering works, cancelled stubs never reach reconcile.
    actions = reconcile([], [], [], CAL, {CAL})
    assert actions == []


def test_update_google_invalid_start_tombstones_instead_of_reseeding(monkeypatch):
    """Invalid start time used to delete_mapping only — cancelled id then re-created Apple blanks."""
    event = NormalizedEvent(
        uid="blank-apple",
        calendar_href=CAL,
        summary="",
        description="",
        location="",
        start=NOW,
        end=NOW,
        all_day=False,
        rrule=None,
        etag=None,
        updated=NOW,
        origin="google",
        writable=True,
    )
    mapping = EventMapping(
        apple_uid="blank-apple",
        apple_calendar_href=CAL,
        google_event_id="nfn2ucraq6qfmjjbkrar0nffmk_20261205",
        apple_etag='"3592499437052398"',
        google_etag='"3592499437052398"',
        origin="google",
        generation=1,
        last_written_hash="x",
    )
    store = MagicMock()

    def update_event(*_args, **_kwargs):
        resp = SimpleNamespace(status=400, reason="Bad Request")
        raise HttpError(resp, b'{"error":{"message":"Invalid start time."}}')

    monkeypatch.setattr("calbridge.google_cal.update_event", update_event)

    counts = apply_actions(
        store,
        "user-1",
        [SyncAction(type="update_google", event=event, mapping=mapping, reason="apple_changed")],
        apple_id="a",
        app_password="p",
        google_refresh="r",
        google_client_id="cid",
        google_client_secret="sec",
    )

    assert counts["skipped_google"] == 1
    store.add_tombstone.assert_called_once_with(
        "user-1",
        apple_uid="blank-apple",
        google_event_id="nfn2ucraq6qfmjjbkrar0nffmk_20261205",
    )
    store.delete_mapping.assert_called_once_with("user-1", "blank-apple", CAL)
