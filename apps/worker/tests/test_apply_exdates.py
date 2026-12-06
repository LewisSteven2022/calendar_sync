"""create/update Google must cancel instances for Apple EXDATEs."""

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock
from zoneinfo import ZoneInfo

from calbridge.apply import apply_actions
from calbridge.mapper import DEFAULT_EVENT_TIMEZONE
from calbridge.models import EventMapping, NormalizedEvent, SyncAction


def _event(**kwargs) -> NormalizedEvent:
    zone = ZoneInfo(DEFAULT_EVENT_TIMEZONE)
    base = dict(
        uid="0E301AB4-AF70-4559-B113-242F2A6B1FDB",
        calendar_href="https://caldav/sind/",
        summary="Luca swimming lesson",
        description="",
        location="",
        start=datetime(2026, 10, 16, 10, 30, tzinfo=zone),
        end=datetime(2026, 10, 16, 11, 0, tzinfo=zone),
        all_day=False,
        rrule="FREQ=WEEKLY",
        etag='"a1"',
        updated=datetime(2026, 12, 6, 12, 0, tzinfo=zone),
        origin="apple",
        exdates=(datetime(2026, 12, 25, 10, 30, tzinfo=zone),),
    )
    base.update(kwargs)
    return NormalizedEvent(**base)


def test_update_google_cancels_exdate_instances(monkeypatch):
    store = MagicMock()
    cancelled: list[str] = []

    def update_event(*_args, **_kwargs):
        return {"id": "jkqiak9vm569gpuvbmkcnghtcc", "etag": '"g2"'}

    def cancel_recurring_exdates(_r, _c, _s, master_id, exdates):
        cancelled.append((master_id, tuple(exdates)))
        return len(exdates)

    monkeypatch.setattr("calbridge.google_cal.update_event", update_event)
    monkeypatch.setattr("calbridge.google_cal.cancel_recurring_exdates", cancel_recurring_exdates)

    event = _event()
    mapping = EventMapping(
        apple_uid=event.uid,
        apple_calendar_href=event.calendar_href,
        google_event_id="jkqiak9vm569gpuvbmkcnghtcc",
        apple_etag='"a0"',
        google_etag='"g1"',
        origin="apple",
        generation=1,
        last_written_hash="stale",
    )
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
    assert counts["cancel_google_instance"] == 1
    assert cancelled == [("jkqiak9vm569gpuvbmkcnghtcc", event.exdates)]
