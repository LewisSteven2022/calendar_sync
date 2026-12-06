"""Removing an Apple EXDATE must restore that Google occurrence."""

from datetime import datetime
from unittest.mock import MagicMock
from zoneinfo import ZoneInfo

from calbridge.apply import apply_actions
from calbridge.mapper import DEFAULT_EVENT_TIMEZONE
from calbridge.models import EventMapping, NormalizedEvent, SyncAction


def test_sync_exdates_restores_instance_no_longer_in_apple_exdates(monkeypatch):
    from calbridge.google_cal import sync_recurring_exdates

    zone = ZoneInfo(DEFAULT_EVENT_TIMEZONE)
    master = "jkqiak9vm569gpuvbmkcnghtcc"
    keep = datetime(2026, 12, 25, 10, 30, tzinfo=zone)

    deleted: list[str] = []
    patched: list[tuple[str, dict]] = []
    instance_items = [
        {
            "id": f"{master}_20261225T103000Z",
            "status": "cancelled",
            "originalStartTime": {
                "dateTime": "2026-12-25T10:30:00Z",
                "timeZone": "Europe/London",
            },
        },
        {
            "id": f"{master}_20270101T103000Z",
            "status": "cancelled",
            "originalStartTime": {
                "dateTime": "2027-01-01T10:30:00Z",
                "timeZone": "Europe/London",
            },
        },
        {
            "id": f"{master}_20261218T103000Z",
            "status": "confirmed",
            "originalStartTime": {
                "dateTime": "2026-12-18T10:30:00Z",
                "timeZone": "Europe/London",
            },
        },
    ]

    class DeleteCall:
        def __init__(self, event_id: str):
            self.event_id = event_id

        def execute(self):
            deleted.append(self.event_id)
            return {}

    class PatchCall:
        def __init__(self, event_id: str, body: dict):
            self.event_id = event_id
            self.body = body

        def execute(self):
            patched.append((self.event_id, self.body))
            return {"etag": '"ok"'}

    class InstancesCall:
        def execute(self):
            return {"items": instance_items}

    class FakeEvents:
        def delete(self, calendarId=None, eventId=None):
            return DeleteCall(eventId)

        def patch(self, calendarId=None, eventId=None, body=None):
            return PatchCall(eventId, body or {})

        def instances(self, **_kwargs):
            return InstancesCall()

    class FakeService:
        def events(self):
            return FakeEvents()

    monkeypatch.setattr("calbridge.google_cal._service", lambda *_a, **_k: FakeService())

    cancelled, restored = sync_recurring_exdates("r", "c", "s", master, [keep])
    assert cancelled == 1
    assert f"{master}_20261225T103000Z" in deleted
    assert restored == 1
    assert patched[0][0] == f"{master}_20270101T103000Z"
    assert patched[0][1]["status"] == "confirmed"


def test_update_google_restores_removed_exdate(monkeypatch):
    store = MagicMock()
    sync_calls: list[tuple] = []

    def update_event(*_a, **_k):
        return {"id": "jkqiak9vm569gpuvbmkcnghtcc", "etag": '"g2"'}

    def sync_recurring_exdates(_r, _c, _s, master_id, exdates):
        sync_calls.append((master_id, tuple(exdates)))
        return (0, 1)

    monkeypatch.setattr("calbridge.google_cal.update_event", update_event)
    monkeypatch.setattr("calbridge.google_cal.sync_recurring_exdates", sync_recurring_exdates)

    zone = ZoneInfo(DEFAULT_EVENT_TIMEZONE)
    event = NormalizedEvent(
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
        exdates=(),
    )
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
    assert sync_calls == [("jkqiak9vm569gpuvbmkcnghtcc", ())]
    assert counts.get("restore_google_instance", 0) == 1
