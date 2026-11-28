from datetime import datetime, timezone

from calbridge.ics import ics_to_normalized, normalized_to_ics
from calbridge.models import NormalizedEvent


def test_ics_round_trip_keeps_summary_and_uid():
    event = NormalizedEvent(
        uid="abc-123",
        calendar_href="cal",
        summary="Bread delivery",
        description="Back door",
        location="St Helier",
        start=datetime(2026, 11, 28, 10, 0, tzinfo=timezone.utc),
        end=datetime(2026, 11, 28, 10, 30, tzinfo=timezone.utc),
        all_day=False,
        rrule=None,
        etag=None,
        updated=None,
        origin="apple",
    )
    ics = normalized_to_ics(event)
    restored = ics_to_normalized(ics, "cal", None, True)
    assert restored is not None
    assert restored.uid == "abc-123"
    assert restored.summary == "Bread delivery"
    assert restored.location == "St Helier"
