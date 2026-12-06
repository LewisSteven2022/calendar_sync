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

    def sync_recurring_exdates(_r, _c, _s, master_id, exdates):
        cancelled.append((master_id, tuple(exdates)))
        return len(exdates), 0

    monkeypatch.setattr("calbridge.google_cal.update_event", update_event)
    monkeypatch.setattr("calbridge.google_cal.sync_recurring_exdates", sync_recurring_exdates)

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


def test_failed_exdate_cancel_keeps_hash_retryable(monkeypatch):
    """If instance cancel fails, do not lock last_written_hash to the EXDATE content."""
    from calbridge.mapper import event_hash

    store = MagicMock()

    def update_event(*_args, **_kwargs):
        return {"id": "jkqiak9vm569gpuvbmkcnghtcc", "etag": '"g2"'}

    def sync_recurring_exdates(_r, _c, _s, master_id, exdates):
        # Simulate a hard failure on every instance (rate limit, 500, etc.).
        return 0, 0

    monkeypatch.setattr("calbridge.google_cal.update_event", update_event)
    monkeypatch.setattr("calbridge.google_cal.sync_recurring_exdates", sync_recurring_exdates)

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
    # Final upsert must not claim EXDATEs were applied.
    final_mapping = store.upsert_mapping.call_args.args[1]
    assert final_mapping.last_written_hash != event_hash(event)
    without = event_hash(
        NormalizedEvent(**{**event.__dict__, "exdates": ()})
    )
    assert final_mapping.last_written_hash == without


def test_already_gone_exdate_cancels_still_refresh_google_etag(monkeypatch):
    """404/410 applies must refresh mapping.google_etag after the series mutate path."""
    store = MagicMock()

    def update_event(*_args, **_kwargs):
        return {"id": "jkqiak9vm569gpuvbmkcnghtcc", "etag": '"g2"'}

    def sync_recurring_exdates(_r, _c, _s, master_id, exdates):
        return len(exdates), 0

    def get_event(*_args, **_kwargs):
        return {"id": "jkqiak9vm569gpuvbmkcnghtcc", "etag": '"g-after-cancel"'}

    monkeypatch.setattr("calbridge.google_cal.update_event", update_event)
    monkeypatch.setattr("calbridge.google_cal.sync_recurring_exdates", sync_recurring_exdates)
    monkeypatch.setattr("calbridge.google_cal.get_event", get_event)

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
    assert mapping.google_etag == '"g-after-cancel"'


def test_cancel_recurring_exdates_counts_already_gone_as_success(monkeypatch):
    """404/410 mean the instance is already absent — treat as applied for retry purposes."""
    from calbridge.google_cal import cancel_recurring_exdates

    class Gone(Exception):
        def __init__(self):
            self.resp = SimpleNamespace(status=404)

    calls = {"n": 0}

    class FakeEvents:
        def delete(self, **_kwargs):
            return self

        def execute(self):
            calls["n"] += 1
            raise Gone()

    class FakeService:
        def events(self):
            return FakeEvents()

    monkeypatch.setattr("calbridge.google_cal._service", lambda *_a, **_k: FakeService())
    monkeypatch.setattr("calbridge.google_cal.is_resource_gone", lambda exc: False)

    zone = ZoneInfo(DEFAULT_EVENT_TIMEZONE)
    done = cancel_recurring_exdates(
        "r",
        "c",
        "s",
        "master1",
        [datetime(2026, 12, 25, 10, 30, tzinfo=zone)],
    )
    assert done == 1
    assert calls["n"] == 1
