from datetime import datetime, timezone

from calbridge.engine import reconcile
from calbridge.mapper import event_hash
from calbridge.models import EventMapping, NormalizedEvent

CAL = "https://caldav.example/personal/"
NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)


def _apple(**kwargs) -> NormalizedEvent:
    base = dict(
        uid="uid-1",
        calendar_href=CAL,
        summary="Dentist",
        description="",
        location="",
        start=NOW,
        end=NOW,
        all_day=False,
        rrule=None,
        etag='"apple-1"',
        updated=NOW,
        origin="apple",
        writable=True,
    )
    base.update(kwargs)
    return NormalizedEvent(**base)


def _google(**kwargs) -> NormalizedEvent:
    base = dict(
        uid="uid-1",
        calendar_href=CAL,
        summary="Dentist",
        description="",
        location="",
        start=NOW,
        end=NOW,
        all_day=False,
        rrule=None,
        etag='"google-1"',
        updated=NOW,
        origin="apple",
        google_event_id="g-1",
        writable=True,
    )
    base.update(kwargs)
    return NormalizedEvent(**base)


def test_new_apple_event_creates_google():
    actions = reconcile([_apple()], [], [], CAL, {CAL})
    assert [a.type for a in actions] == ["create_google"]


def test_echo_loop_skipped_when_hash_and_etags_match():
    apple = _apple()
    google = _google()
    mapping = EventMapping(
        apple_uid="uid-1",
        apple_calendar_href=CAL,
        google_event_id="g-1",
        apple_etag='"apple-1"',
        google_etag='"google-1"',
        origin="apple",
        generation=1,
        last_written_hash=event_hash(apple),
    )
    actions = reconcile([apple], [google], [mapping], CAL, {CAL})
    assert actions == []


def test_apple_edit_updates_google():
    apple = _apple(summary="Dentist moved", etag='"apple-2"')
    google = _google()
    mapping = EventMapping(
        apple_uid="uid-1",
        apple_calendar_href=CAL,
        google_event_id="g-1",
        apple_etag='"apple-1"',
        google_etag='"google-1"',
        origin="apple",
        generation=1,
        last_written_hash=event_hash(_apple()),
    )
    actions = reconcile([apple], [google], [mapping], CAL, {CAL})
    assert [a.type for a in actions] == ["update_google"]


def test_google_newer_conflict_updates_apple_when_writable():
    apple = _apple(etag='"apple-2"', updated=NOW)
    google = _google(
        summary="Changed in Gmail",
        etag='"google-2"',
        updated=datetime(2026, 11, 28, 13, 0, tzinfo=timezone.utc),
    )
    mapping = EventMapping(
        apple_uid="uid-1",
        apple_calendar_href=CAL,
        google_event_id="g-1",
        apple_etag='"apple-1"',
        google_etag='"google-1"',
        origin="apple",
        generation=1,
        last_written_hash="old",
    )
    actions = reconcile([apple], [google], [mapping], CAL, {CAL})
    assert [a.type for a in actions] == ["update_apple"]


def test_read_only_shared_calendar_does_not_write_back():
    shared = "https://caldav.example/family/"
    apple = _apple(calendar_href=shared, etag='"apple-2"')
    google = _google(
        calendar_href=shared,
        summary="Family dinner moved",
        etag='"google-2"',
        updated=datetime(2026, 11, 28, 15, 0, tzinfo=timezone.utc),
    )
    mapping = EventMapping(
        apple_uid="uid-1",
        apple_calendar_href=shared,
        google_event_id="g-1",
        apple_etag='"apple-1"',
        google_etag='"google-1"',
        origin="apple",
        generation=1,
        last_written_hash="old",
    )
    actions = reconcile([apple], [google], [mapping], CAL, set())
    assert actions == [] or all(a.type != "update_apple" for a in actions)


def test_unmapped_google_event_creates_on_default_icloud():
    google = _google(uid="google:g-9", google_event_id="g-9", origin="google")
    actions = reconcile([], [google], [], CAL, {CAL})
    assert actions[0].type == "create_apple"
    assert actions[0].event is not None
    assert actions[0].event.calendar_href == CAL


def test_unmapped_apple_adopts_existing_google_by_apple_uid():
    """If a Google copy already carries private appleUid, update it — do not insert another."""
    apple = _apple(uid="amex-1", summary="Amex payments due", all_day=True)
    google = _google(
        uid="amex-1",
        google_event_id="g-orphan-1",
        summary="Amex payments due",
        all_day=True,
        etag='"google-orphan"',
    )
    actions = reconcile([apple], [google], [], CAL, {CAL})
    assert len(actions) == 1
    assert actions[0].type == "update_google"
    assert actions[0].reason == "adopt_existing_google"
    assert actions[0].mapping is not None
    assert actions[0].mapping.google_event_id == "g-orphan-1"


def test_google_missing_adopts_sibling_copy_instead_of_recreate():
    """Mapped Google id gone from the list, but another copy with the same appleUid exists."""
    apple = _apple(uid="amex-1", summary="Amex payments due", all_day=True)
    sibling = _google(
        uid="amex-1",
        google_event_id="g-sibling",
        summary="Amex payments due",
        all_day=True,
        etag='"google-sibling"',
    )
    mapping = EventMapping(
        apple_uid="amex-1",
        apple_calendar_href=CAL,
        google_event_id="g-deleted",
        apple_etag='"apple-1"',
        google_etag='"google-old"',
        origin="apple",
        generation=2,
        last_written_hash="old",
    )
    actions = reconcile([apple], [sibling], [mapping], CAL, {CAL})
    assert len(actions) == 1
    assert actions[0].type == "update_google"
    assert actions[0].reason == "google_missing_adopt"
    assert actions[0].mapping is not None
    assert actions[0].mapping.google_event_id == "g-sibling"
    assert actions[0].mapping.generation == 2


def test_google_missing_honors_delete_instead_of_recreate():
    apple = _apple(uid="amex-1")
    mapping = EventMapping(
        apple_uid="amex-1",
        apple_calendar_href=CAL,
        google_event_id="g-deleted",
        apple_etag='"apple-1"',
        google_etag='"google-old"',
        origin="apple",
        generation=1,
        last_written_hash="old",
    )
    actions = reconcile([apple], [], [mapping], CAL, {CAL})
    assert [a.type for a in actions] == ["delete_apple"]
    assert actions[0].reason == "google_deleted"
    assert actions[0].extra.get("delete_remote") == "1"


def test_tombstoned_apple_uid_skips_create_google():
    apple = _apple(uid="gone-1")
    actions = reconcile(
        [apple],
        [],
        [],
        CAL,
        {CAL},
        tombstoned_apple_uids={"gone-1"},
    )
    assert actions == []


def test_both_sides_missing_drops_mapping_without_remote_delete():
    """Orphan maps must not trigger CalDAV full-calendar scans via delete_event."""
    mapping = EventMapping(
        apple_uid="orphan-1",
        apple_calendar_href=CAL,
        google_event_id="g-gone",
        apple_etag='"a"',
        google_etag='"g"',
        origin="apple",
        generation=1,
        last_written_hash="x",
    )
    actions = reconcile([], [], [mapping], CAL, {CAL})
    assert len(actions) == 1
    assert actions[0].type == "delete_apple"
    assert actions[0].extra.get("delete_remote") == "0"
