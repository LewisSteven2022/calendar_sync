"""Single-occurrence deletes on recurring events must cancel Google instances."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from calbridge.google_cal import google_instance_id
from calbridge.ics import ics_to_normalized, normalized_to_ics
from calbridge.mapper import DEFAULT_EVENT_TIMEZONE, event_hash
from calbridge.models import NormalizedEvent


ICS_WITH_EXDATE = """BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:0E301AB4-AF70-4559-B113-242F2A6B1FDB
SUMMARY:Luca swimming lesson
DTSTART;TZID=Europe/Jersey:20261016T103000
DTEND;TZID=Europe/Jersey:20261016T110000
RRULE:FREQ=WEEKLY
EXDATE;TZID=Europe/Jersey:20261225T103000
EXDATE;TZID=Europe/Jersey:20270101T103000
END:VEVENT
END:VCALENDAR
"""


def test_ics_parses_exdates_from_apple_recurring_event():
    event = ics_to_normalized(ICS_WITH_EXDATE, "https://caldav/sind/", None, True)
    assert event is not None
    assert event.rrule == "FREQ=WEEKLY"
    assert len(event.exdates) == 2
    zone = ZoneInfo("Europe/Jersey")
    assert event.exdates[0] == datetime(2026, 12, 25, 10, 30, tzinfo=zone)
    assert event.exdates[1] == datetime(2027, 1, 1, 10, 30, tzinfo=zone)


def test_event_hash_changes_when_exdate_added():
    base = NormalizedEvent(
        uid="uid-1",
        calendar_href="cal",
        summary="Swim",
        description="",
        location="",
        start=datetime(2026, 10, 16, 10, 30, tzinfo=ZoneInfo(DEFAULT_EVENT_TIMEZONE)),
        end=datetime(2026, 10, 16, 11, 0, tzinfo=ZoneInfo(DEFAULT_EVENT_TIMEZONE)),
        all_day=False,
        rrule="FREQ=WEEKLY",
        etag='"a1"',
        updated=None,
        origin="apple",
        exdates=(),
    )
    skipped = NormalizedEvent(
        **{
            **base.__dict__,
            "exdates": (datetime(2026, 12, 25, 10, 30, tzinfo=ZoneInfo(DEFAULT_EVENT_TIMEZONE)),),
        }
    )
    assert event_hash(base) != event_hash(skipped)


def test_google_instance_id_uses_utc_stamp():
    master = "jkqiak9vm569gpuvbmkcnghtcc"
    # Winter: Europe/Jersey == UTC
    winter = datetime(2026, 12, 25, 10, 30, tzinfo=ZoneInfo("Europe/Jersey"))
    assert google_instance_id(master, winter) == f"{master}_20261225T103000Z"
    # Summer BST: 10:30 local == 09:30 UTC
    summer = datetime(2026, 7, 10, 10, 30, tzinfo=ZoneInfo("Europe/Jersey"))
    assert google_instance_id(master, summer) == f"{master}_20260710T093000Z"


def test_google_instance_id_all_day_uses_date_only():
    master = "allday123"
    assert google_instance_id(master, date(2026, 12, 25)) == f"{master}_20261225"


def test_google_instance_id_fixed_offset_uses_wall_clock_in_local_zone():
    """Apple sometimes emits TZID=\"UTC+01:00\"; wall clock must stay local, not +01→UTC."""
    from datetime import timedelta, timezone as dt_timezone

    master = "jkqiak9vm569gpuvbmkcnghtcc"
    # Winter occurrence labeled with a fixed +01 offset (common iCloud quirk).
    fixed = datetime(2026, 12, 25, 10, 30, tzinfo=dt_timezone(timedelta(hours=1)))
    assert google_instance_id(master, fixed) == f"{master}_20261225T103000Z"


def test_ics_exdate_with_utc_offset_tzid_matches_jersey_winter_instance():
    ics = """BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:swim-1
SUMMARY:Swim
DTSTART;TZID="UTC+01:00":20261016T103000
DTEND;TZID="UTC+01:00":20261016T110000
RRULE:FREQ=WEEKLY
EXDATE;TZID="UTC+01:00":20261225T103000
END:VEVENT
END:VCALENDAR
"""
    event = ics_to_normalized(ics, "cal", None, True)
    assert event is not None
    assert len(event.exdates) == 1
    assert google_instance_id("master", event.exdates[0]) == "master_20261225T103000Z"


def test_ics_round_trip_preserves_exdates():
    event = ics_to_normalized(ICS_WITH_EXDATE, "cal", None, True)
    assert event is not None
    restored = ics_to_normalized(normalized_to_ics(event), "cal", None, True)
    assert restored is not None
    assert restored.exdates == event.exdates


def test_reconcile_pushes_google_when_exdate_hash_changes_but_etag_matches():
    """After deploy, EXDATEs enter the hash; Apple etag may already match the mapping."""
    from calbridge.engine import reconcile
    from calbridge.models import EventMapping

    cal = "https://caldav/sind/"
    zone = ZoneInfo("Europe/Jersey")
    apple = NormalizedEvent(
        uid="0E301AB4-AF70-4559-B113-242F2A6B1FDB",
        calendar_href=cal,
        summary="Luca swimming lesson",
        description="",
        location="",
        start=datetime(2026, 10, 16, 10, 30, tzinfo=zone),
        end=datetime(2026, 10, 16, 11, 0, tzinfo=zone),
        all_day=False,
        rrule="FREQ=WEEKLY",
        etag='"apple-same"',
        updated=datetime(2026, 12, 6, 12, 0, tzinfo=zone),
        origin="apple",
        exdates=(datetime(2026, 12, 25, 10, 30, tzinfo=zone),),
    )
    google = NormalizedEvent(
        **{
            **apple.__dict__,
            "google_event_id": "jkqiak9vm569gpuvbmkcnghtcc",
            "etag": '"google-1"',
            "exdates": (),
        }
    )
    # Old hash from before EXDATEs were part of the fingerprint.
    stale = NormalizedEvent(**{**apple.__dict__, "exdates": ()})
    mapping = EventMapping(
        apple_uid=apple.uid,
        apple_calendar_href=cal,
        google_event_id="jkqiak9vm569gpuvbmkcnghtcc",
        apple_etag='"apple-same"',
        google_etag='"google-1"',
        origin="apple",
        generation=1,
        last_written_hash=event_hash(stale),
    )
    actions = reconcile([apple], [google], [mapping], cal, {cal})
    assert [a.type for a in actions] == ["update_google"]


def test_google_newer_update_apple_preserves_apple_exdates():
    """Cancelling Google instances must not wipe EXDATEs when writing Apple back."""
    from calbridge.engine import reconcile
    from calbridge.models import EventMapping

    cal = "https://caldav/sind/"
    zone = ZoneInfo("Europe/Jersey")
    exdates = (
        datetime(2026, 12, 25, 10, 30, tzinfo=zone),
        datetime(2027, 1, 1, 10, 30, tzinfo=zone),
    )
    apple = NormalizedEvent(
        uid="0E301AB4-AF70-4559-B113-242F2A6B1FDB",
        calendar_href=cal,
        summary="Luca swimming lesson",
        description="",
        location="",
        start=datetime(2026, 10, 16, 10, 30, tzinfo=zone),
        end=datetime(2026, 10, 16, 11, 0, tzinfo=zone),
        all_day=False,
        rrule="FREQ=WEEKLY",
        etag='"apple-same"',
        updated=datetime(2026, 12, 6, 12, 0, tzinfo=zone),
        origin="apple",
        exdates=exdates,
    )
    google = NormalizedEvent(
        **{
            **apple.__dict__,
            "summary": "Luca swimming lesson (edited)",
            "google_event_id": "jkqiak9vm569gpuvbmkcnghtcc",
            "etag": '"google-2"',
            "updated": datetime(2026, 12, 6, 13, 0, tzinfo=zone),
            "exdates": (),
        }
    )
    mapping = EventMapping(
        apple_uid=apple.uid,
        apple_calendar_href=cal,
        google_event_id="jkqiak9vm569gpuvbmkcnghtcc",
        apple_etag='"apple-same"',
        google_etag='"google-1"',
        origin="apple",
        generation=1,
        last_written_hash=event_hash(apple),
    )
    actions = reconcile([apple], [google], [mapping], cal, {cal})
    assert [a.type for a in actions] == ["update_apple"]
    assert actions[0].event is not None
    assert actions[0].event.exdates == exdates
    assert actions[0].event.summary == "Luca swimming lesson (edited)"
    assert actions[0].event.uid == apple.uid


def test_google_newer_update_apple_uses_mapping_uid_not_synthetic_google_uid():
    """Unstamped Google events must not rewrite Apple under UID google:{id}."""
    from calbridge.engine import reconcile
    from calbridge.models import EventMapping

    cal = "https://caldav/sind/"
    zone = ZoneInfo("Europe/Jersey")
    start = datetime(2026, 12, 6, 15, 0, tzinfo=zone)
    end = datetime(2026, 12, 6, 16, 0, tzinfo=zone)
    apple = NormalizedEvent(
        uid="34f3ee16-3a3d-4541-a222-d2529d291a15",
        calendar_href=cal,
        summary="Tintos, soft play",
        description="",
        location="",
        start=start,
        end=end,
        all_day=False,
        rrule=None,
        etag='"apple-1"',
        updated=start,
        origin="google",
    )
    google = NormalizedEvent(
        uid="google:v9c1fuot29inaacdfrbeqdf4mg",
        calendar_href=cal,
        summary="Tintos, soft play",
        description="",
        location="Tintos Softplay",
        start=start,
        end=end,
        all_day=False,
        rrule=None,
        etag='"google-2"',
        updated=datetime(2026, 12, 6, 16, 0, tzinfo=zone),
        origin="google",
        google_event_id="v9c1fuot29inaacdfrbeqdf4mg",
    )
    mapping = EventMapping(
        apple_uid=apple.uid,
        apple_calendar_href=cal,
        google_event_id="v9c1fuot29inaacdfrbeqdf4mg",
        apple_etag='"apple-1"',
        google_etag='"google-1"',
        origin="google",
        generation=1,
        last_written_hash=event_hash(apple),
    )
    actions = reconcile([apple], [google], [mapping], cal, {cal})
    assert [a.type for a in actions] == ["update_apple"]
    assert actions[0].event is not None
    assert actions[0].event.uid == apple.uid
    assert not actions[0].event.uid.startswith("google:")
