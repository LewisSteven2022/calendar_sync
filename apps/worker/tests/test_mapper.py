from datetime import date, datetime, timezone

from calbridge.mapper import event_hash, google_to_normalized, newer, normalized_to_google
from calbridge.models import NormalizedEvent


def _timed() -> NormalizedEvent:
    return NormalizedEvent(
        uid="uid-1",
        calendar_href="https://caldav.example/personal/",
        summary="Standup",
        description="Daily",
        location="Zoom",
        start=datetime(2026, 11, 28, 9, 0, tzinfo=timezone.utc),
        end=datetime(2026, 11, 28, 9, 30, tzinfo=timezone.utc),
        all_day=False,
        rrule=None,
        etag='"a1"',
        updated=datetime(2026, 11, 28, 8, 0, tzinfo=timezone.utc),
        origin="apple",
    )


def test_hash_changes_when_title_changes():
    event = _timed()
    other = NormalizedEvent(**{**event.__dict__, "summary": "Planning"})
    assert event_hash(event) != event_hash(other)


def test_google_round_trip_timed():
    event = _timed()
    body = normalized_to_google(event)
    assert body["extendedProperties"]["private"]["appleUid"] == "uid-1"
    restored = google_to_normalized(body | {"id": "g1", "etag": '"g"', "updated": "2026-11-28T08:00:00Z"}, event.calendar_href)
    assert restored.summary == "Standup"
    assert restored.all_day is False
    assert restored.start == event.start


def test_all_day_uses_date_fields():
    event = NormalizedEvent(
        uid="all-day",
        calendar_href="cal",
        summary="Holiday",
        description="",
        location="",
        start=date(2026, 12, 25),
        end=date(2026, 12, 26),
        all_day=True,
        rrule=None,
        etag=None,
        updated=None,
        origin="apple",
    )
    body = normalized_to_google(event)
    assert body["start"] == {"date": "2026-12-25"}
    restored = google_to_normalized(body | {"id": "g2"}, "cal")
    assert restored.all_day is True
    assert restored.start == date(2026, 12, 25)


def test_newer_prefers_later_timestamp():
    earlier = datetime(2026, 1, 1, tzinfo=timezone.utc)
    later = datetime(2026, 1, 2, tzinfo=timezone.utc)
    assert newer(later, earlier) is True
    assert newer(earlier, later) is False
    assert newer(None, later) is False
