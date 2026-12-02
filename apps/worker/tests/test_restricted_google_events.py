"""Google birthday/OOO/etc. must not be patched with Daybridge private props."""

from datetime import date, datetime, timezone

from calbridge.engine import reconcile
from calbridge.google_cal import is_nonfatal_google_write_error
from calbridge.mapper import (
    ensure_google_time_order,
    google_to_normalized,
    google_writes_restricted,
    normalized_to_google,
)
from calbridge.models import EventMapping, NormalizedEvent


def _apple(**kwargs) -> NormalizedEvent:
    base = dict(
        uid="apple-1",
        calendar_href="https://caldav/personal/",
        summary="Party",
        description="",
        location="",
        start=date(2026, 9, 22),
        end=date(2026, 9, 23),
        all_day=True,
        rrule=None,
        etag='"a1"',
        updated=datetime(2026, 9, 1, tzinfo=timezone.utc),
        origin="apple",
    )
    base.update(kwargs)
    return NormalizedEvent(**base)


def _birthday_google() -> NormalizedEvent:
    return google_to_normalized(
        {
            "id": "bday1",
            "summary": "Oscar’s Birthday",
            "eventType": "birthday",
            "etag": '"g1"',
            "updated": "2026-09-01T00:00:00Z",
            "start": {"date": "2026-09-22"},
            "end": {"date": "2026-09-23"},
            "recurrence": ["RRULE:FREQ=YEARLY"],
        },
        "primary",
    )


def test_birthday_event_is_write_restricted():
    event = _birthday_google()
    assert event.google_event_type == "birthday"
    assert google_writes_restricted(event) is True


def test_reconcile_skips_create_apple_for_birthday():
    actions = reconcile([], [_birthday_google()], [], "https://caldav/personal/", {"https://caldav/personal/"})
    assert actions == []


def test_reconcile_skips_update_google_for_mapped_birthday():
    apple = _apple(uid="f0f69156-2fdd-4c4c-8277-4e3757bdb1e3", etag='"a2"')
    google = _birthday_google()
    mapping = EventMapping(
        apple_uid=apple.uid,
        apple_calendar_href=apple.calendar_href,
        google_event_id="bday1",
        apple_etag='"a1"',
        google_etag='"g1"',
        origin="google",
        generation=1,
        last_written_hash="old",
    )
    actions = reconcile([apple], [google], [mapping], apple.calendar_href, {apple.calendar_href})
    assert all(a.type != "update_google" for a in actions)


def test_ensure_google_time_order_fixes_inverted_all_day():
    event = _apple(end=date(2026, 9, 21))
    fixed = ensure_google_time_order(event)
    assert fixed.end == date(2026, 9, 23)
    body = normalized_to_google(fixed)
    assert body["end"]["date"] > body["start"]["date"]


def test_nonfatal_google_errors_detected():
    class Fake:
        status_code = 400

        def __str__(self) -> str:
            return "'birthday' event type must not have private extended properties."

    assert is_nonfatal_google_write_error(Fake()) is True

    class StartBad:
        status_code = 400

        def __str__(self) -> str:
            return "Invalid start time."

    assert is_nonfatal_google_write_error(StartBad()) is True
