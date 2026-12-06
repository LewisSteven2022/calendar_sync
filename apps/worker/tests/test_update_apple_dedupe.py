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
    # Apple etag after put is unknown; must not keep a Google etag as apple_etag.
    assert mapping.apple_etag is None
    assert mapping.last_written_hash == event_hash(written[0])
    store.upsert_mapping.assert_called_once()


def test_create_apple_stamps_google_private_props_without_touching_recurrence(monkeypatch):
    """Stamp must only set appleUid props — a full patch would wipe Google EXDATEs."""
    zone = ZoneInfo(DEFAULT_EVENT_TIMEZONE)
    start = datetime(2026, 12, 6, 15, 0, tzinfo=zone)
    end = datetime(2026, 12, 6, 16, 0, tzinfo=zone)
    event = NormalizedEvent(
        uid="google:v9c1fuot29inaacdfrbeqdf4mg",
        calendar_href="https://caldav/sind/",
        summary="Weekly standup",
        description="",
        location="",
        start=start,
        end=end,
        all_day=False,
        rrule="FREQ=WEEKLY",
        etag='"google-1"',
        updated=start,
        origin="google",
        google_event_id="v9c1fuot29inaacdfrbeqdf4mg",
    )
    stamps: list[dict] = []

    def put_event(_id, _pw, _href, ev):
        return "url"

    def stamp_apple_link(_r, _c, _s, gid, *, apple_uid, calendar_href):
        stamps.append(
            {"gid": gid, "apple_uid": apple_uid, "calendar_href": calendar_href}
        )
        return {"id": gid, "etag": '"google-stamped"'}

    store = MagicMock()
    monkeypatch.setattr("calbridge.icloud.put_event", put_event)
    monkeypatch.setattr("calbridge.google_cal.stamp_apple_link", stamp_apple_link)
    # A full update_event must not be used for stamping recurring masters.
    monkeypatch.setattr(
        "calbridge.google_cal.update_event",
        lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("update_event must not stamp")),
    )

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

    assert len(stamps) == 1
    assert stamps[0]["gid"] == "v9c1fuot29inaacdfrbeqdf4mg"
    assert not stamps[0]["apple_uid"].startswith("google:")
    assert stamps[0]["calendar_href"] == event.calendar_href
    mapping = store.upsert_mapping.call_args.args[1]
    assert mapping.google_etag == '"google-stamped"'
    assert mapping.apple_uid == stamps[0]["apple_uid"]
    # Must not store the Google etag as the Apple etag.
    assert mapping.apple_etag is None


def test_stamp_apple_link_patch_body_is_private_props_only():
    from calbridge.google_cal import stamp_apple_link_body

    body = stamp_apple_link_body(
        apple_uid="34f3ee16-3a3d-4541-a222-d2529d291a15",
        calendar_href="https://caldav/sind/",
    )
    assert set(body.keys()) == {"extendedProperties"}
    assert body["extendedProperties"]["private"]["appleUid"] == "34f3ee16-3a3d-4541-a222-d2529d291a15"
    assert "recurrence" not in body
    assert "summary" not in body
    assert "start" not in body


def test_create_apple_stamp_failure_clears_google_etag_for_retry(monkeypatch):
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

    monkeypatch.setattr("calbridge.icloud.put_event", lambda *_a, **_k: "url")
    monkeypatch.setattr(
        "calbridge.google_cal.stamp_apple_link",
        lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("quota")),
    )
    store = MagicMock()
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
    mapping = store.upsert_mapping.call_args.args[1]
    assert mapping.google_event_id == "v9c1fuot29inaacdfrbeqdf4mg"
    assert mapping.google_etag is None


def test_update_apple_retries_stamp_apple_link(monkeypatch):
    zone = ZoneInfo(DEFAULT_EVENT_TIMEZONE)
    start = datetime(2026, 12, 6, 15, 0, tzinfo=zone)
    end = datetime(2026, 12, 6, 16, 0, tzinfo=zone)
    mapping = EventMapping(
        apple_uid="34f3ee16-3a3d-4541-a222-d2529d291a15",
        apple_calendar_href="https://caldav/sind/",
        google_event_id="v9c1fuot29inaacdfrbeqdf4mg",
        apple_etag=None,
        google_etag=None,
        origin="google",
        generation=1,
        last_written_hash="stale",
    )
    event = NormalizedEvent(
        uid=mapping.apple_uid,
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
    stamps: list[str] = []

    monkeypatch.setattr("calbridge.icloud.put_event", lambda *_a, **_k: "url")

    def stamp_apple_link(_r, _c, _s, gid, *, apple_uid, calendar_href):
        stamps.append(apple_uid)
        return {"id": gid, "etag": '"stamped"'}

    monkeypatch.setattr("calbridge.google_cal.stamp_apple_link", stamp_apple_link)
    store = MagicMock()
    apply_actions(
        store,
        "user-1",
        [SyncAction(type="update_apple", event=event, mapping=mapping, reason="google_newer")],
        "apple@example.com",
        "pw",
        "refresh",
        "cid",
        "csecret",
    )
    assert stamps == [mapping.apple_uid]
    assert mapping.google_etag == '"stamped"'
