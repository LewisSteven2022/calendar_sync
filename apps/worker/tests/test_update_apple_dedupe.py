"""update_apple must not spawn a new Apple UID each sync."""

from datetime import datetime
from zoneinfo import ZoneInfo
from unittest.mock import MagicMock

from calbridge.apply import apply_actions
from calbridge.mapper import DEFAULT_EVENT_TIMEZONE, event_hash
from calbridge.models import EventMapping, NormalizedEvent, SyncAction


def test_update_apple_refreshes_google_etag_and_keeps_mapping_uid(monkeypatch):
    zone = ZoneInfo(DEFAULT_EVENT_TIMEZONE)
    start = datetime(2026, 12, 6, 15, 0, tzinfo=zone)
    end = datetime(2026, 12, 6, 16, 0, tzinfo=zone)
    mapping = EventMapping(
        apple_uid="34f3ee16-3a3d-4541-a222-d2529d291a15",
        apple_calendar_href="https://caldav/sind/",
        google_event_id="v9c1fuot29inaacdfrbeqdf4mg",
        apple_etag='"apple-1"',
        google_etag='"google-old"',
        origin="google",
        generation=1,
        last_written_hash="stale",
    )
    event = NormalizedEvent(
        uid="google:v9c1fuot29inaacdfrbeqdf4mg",
        calendar_href=mapping.apple_calendar_href,
        summary="Tintos, soft play",
        description="",
        location="Tintos Softplay",
        start=start,
        end=end,
        all_day=False,
        rrule=None,
        etag='"google-new"',
        updated=start,
        origin="google",
        google_event_id=mapping.google_event_id,
    )
    written: list[NormalizedEvent] = []

    def put_event(_id, _pw, _href, ev):
        written.append(ev)
        return "url"

    store = MagicMock()
    monkeypatch.setattr("calbridge.icloud.put_event", put_event)

    counts = apply_actions(
        store,
        "user-1",
        [SyncAction(type="update_apple", event=event, mapping=mapping, reason="google_newer")],
        "apple@example.com",
        "pw",
        "refresh",
        "cid",
        "csecret",
    )

    assert counts["update_apple"] == 1
    assert len(written) == 1
    assert written[0].uid == mapping.apple_uid
    assert mapping.google_etag == '"google-new"'
    assert mapping.last_written_hash == event_hash(written[0])
    store.upsert_mapping.assert_called_once()


def test_create_apple_stamps_google_private_props(monkeypatch):
    zone = ZoneInfo(DEFAULT_EVENT_TIMEZONE)
    start = datetime(2026, 12, 6, 15, 0, tzinfo=zone)
    end = datetime(2026, 12, 6, 16, 0, tzinfo=zone)
    event = NormalizedEvent(
        uid="google:v9c1fuot29inaacdfrbeqdf4mg",
        calendar_href="https://caldav/sind/",
        summary="Tintos, soft play",
        description="",
        location="",
        start=start,
        end=end,
        all_day=False,
        rrule=None,
        etag='"google-1"',
        updated=start,
        origin="google",
        google_event_id="v9c1fuot29inaacdfrbeqdf4mg",
    )
    stamped: list[tuple[str, NormalizedEvent]] = []

    def put_event(_id, _pw, _href, ev):
        return "url"

    def update_event(_r, _c, _s, gid, ev):
        stamped.append((gid, ev))
        return {"id": gid, "etag": '"google-stamped"'}

    store = MagicMock()
    monkeypatch.setattr("calbridge.icloud.put_event", put_event)
    monkeypatch.setattr("calbridge.google_cal.update_event", update_event)

    apply_actions(
        store,
        "user-1",
        [
            SyncAction(
                type="create_apple",
                event=event,
                mapping=None,
                reason="new_google_event",
                extra={"calendar_href": event.calendar_href},
            )
        ],
        "apple@example.com",
        "pw",
        "refresh",
        "cid",
        "csecret",
    )

    assert len(stamped) == 1
    assert stamped[0][0] == "v9c1fuot29inaacdfrbeqdf4mg"
    assert not stamped[0][1].uid.startswith("google:")
    mapping = store.upsert_mapping.call_args.args[1]
    assert mapping.google_etag == '"google-stamped"'
    assert mapping.apple_uid == stamped[0][1].uid
