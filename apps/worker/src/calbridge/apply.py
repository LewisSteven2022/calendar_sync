from __future__ import annotations

import threading
from datetime import datetime, timezone
from uuid import uuid4

from calbridge import google_cal, icloud
from calbridge.mapper import event_hash
from calbridge.models import EventMapping, NormalizedEvent, SyncAction
from calbridge.store import Store

_user_locks_guard = threading.Lock()
_user_locks: dict[str, threading.Lock] = {}


def _lock_for(user_id: str) -> threading.Lock:
    with _user_locks_guard:
        lock = _user_locks.get(user_id)
        if lock is None:
            lock = threading.Lock()
            _user_locks[user_id] = lock
        return lock


def apply_actions(
    store: Store,
    user_id: str,
    actions: list[SyncAction],
    apple_id: str,
    app_password: str,
    google_refresh: str,
    google_client_id: str,
    google_client_secret: str,
) -> dict[str, int]:
    counts = {
        "create_google": 0,
        "update_google": 0,
        "delete_google": 0,
        "create_apple": 0,
        "update_apple": 0,
        "delete_apple": 0,
        "skipped_google": 0,
        "cancel_google_instance": 0,
        "restore_google_instance": 0,
    }
    for action in actions:
        counts[action.type] = counts.get(action.type, 0) + 1
        if action.type == "create_google" and action.event:
            try:
                created = google_cal.create_event(
                    google_refresh, google_client_id, google_client_secret, action.event
                )
            except Exception as exc:
                if google_cal.is_nonfatal_google_write_error(exc):
                    counts["skipped_google"] += 1
                    print(f"worker: skip create_google for {action.event.uid}: {exc}")
                    continue
                raise
            generation = (action.mapping.generation + 1) if action.mapping else 1
            mapping = EventMapping(
                apple_uid=action.event.uid,
                apple_calendar_href=action.event.calendar_href,
                google_event_id=created["id"],
                apple_etag=action.event.etag,
                google_etag=created.get("etag"),
                origin="apple",
                generation=generation,
                last_written_hash=_hash_until_exdates_applied(action.event),
            )
            store.upsert_mapping(user_id, mapping)
            cancelled, restored = _sync_exdates(
                google_refresh,
                google_client_id,
                google_client_secret,
                created["id"],
                action.event,
            )
            counts["cancel_google_instance"] += cancelled
            counts["restore_google_instance"] += restored
            _finalize_exdate_hash(store, user_id, mapping, action.event, cancelled)
            if cancelled or restored:
                _refresh_mapping_google_etag(
                    store,
                    user_id,
                    mapping,
                    google_refresh,
                    google_client_id,
                    google_client_secret,
                )
        elif action.type == "update_google" and action.event and action.mapping:
            try:
                still_mapped = _update_or_recreate_google(
                    store,
                    user_id,
                    action,
                    google_refresh,
                    google_client_id,
                    google_client_secret,
                )
            except Exception as exc:
                if google_cal.is_nonfatal_google_write_error(exc):
                    counts["skipped_google"] += 1
                    print(
                        f"worker: skip update_google for {action.mapping.google_event_id}: {exc}"
                    )
                    # Tombstone the Google id so cancelled/unwritable rows cannot reseed
                    # create_apple on the next pass after the mapping is dropped.
                    store.add_tombstone(
                        user_id,
                        apple_uid=action.mapping.apple_uid,
                        google_event_id=action.mapping.google_event_id,
                    )
                    store.delete_mapping(
                        user_id,
                        action.mapping.apple_uid,
                        action.mapping.apple_calendar_href,
                    )
                    continue
                raise
            if not still_mapped:
                continue
            cancelled, restored = _sync_exdates(
                google_refresh,
                google_client_id,
                google_client_secret,
                action.mapping.google_event_id,
                action.event,
            )
            counts["cancel_google_instance"] += cancelled
            counts["restore_google_instance"] += restored
            _finalize_exdate_hash(store, user_id, action.mapping, action.event, cancelled)
            # Instance cancels/restores bump the series etag; refresh so the next tick
            # does not treat that as "Google newer" and rewrite Apple without EXDATEs.
            if cancelled or restored:
                _refresh_mapping_google_etag(
                    store,
                    user_id,
                    action.mapping,
                    google_refresh,
                    google_client_id,
                    google_client_secret,
                )
        elif action.type == "delete_google":
            google_id = action.extra.get("google_event_id") or (action.mapping.google_event_id if action.mapping else None)
            apple_uid = action.mapping.apple_uid if action.mapping else action.extra.get("apple_uid")
            if google_id:
                try:
                    google_cal.delete_event(google_refresh, google_client_id, google_client_secret, google_id)
                except Exception as exc:
                    # Already gone on Google — drop the mapping anyway.
                    if not google_cal.is_resource_gone(exc):
                        raise
            store.add_tombstone(user_id, apple_uid=apple_uid, google_event_id=google_id)
            if action.mapping:
                store.delete_mapping(user_id, action.mapping.apple_uid, action.mapping.apple_calendar_href)
        elif action.type == "create_apple" and action.event:
            href = action.extra.get("calendar_href") or action.event.calendar_href
            apple_event = action.event
            if apple_event.uid.startswith("google:"):
                apple_event = NormalizedEvent(
                    **{**apple_event.__dict__, "uid": str(uuid4()), "calendar_href": href, "origin": "google"}
                )
            icloud.put_event(apple_id, app_password, href, apple_event)
            gid = action.event.google_event_id or ""
            google_etag = action.event.etag
            # Stamp Google with appleUid so later syncs do not keep seeing uid=google:{id}
            # and rewrite Apple under a new CalDAV UID every tick.
            if gid:
                try:
                    stamped = google_cal.stamp_apple_link(
                        google_refresh,
                        google_client_id,
                        google_client_secret,
                        gid,
                        apple_uid=apple_event.uid,
                        calendar_href=href,
                    )
                    google_etag = stamped.get("etag") or google_etag
                except Exception as exc:
                    # Leave google_etag unset so the next sync retries the stamp.
                    google_etag = None
                    if not google_cal.is_nonfatal_google_write_error(exc):
                        print(f"worker: skip stamp appleUid on {gid}: {exc}")
            store.upsert_mapping(
                user_id,
                EventMapping(
                    apple_uid=apple_event.uid,
                    apple_calendar_href=href,
                    google_event_id=gid,
                    # CalDAV put does not return an etag here; never store Google's.
                    apple_etag=None,
                    google_etag=google_etag,
                    origin="google",
                    generation=1,
                    last_written_hash=event_hash(apple_event),
                ),
            )
        elif action.type == "update_apple" and action.event:
            to_write = action.event
            if action.mapping and to_write.uid != action.mapping.apple_uid:
                to_write = NormalizedEvent(
                    **{**to_write.__dict__, "uid": action.mapping.apple_uid}
                )
            icloud.put_event(apple_id, app_password, to_write.calendar_href, to_write)
            if action.mapping:
                # action.event carries the Google etag that triggered this write.
                action.mapping.google_etag = action.event.etag
                action.mapping.apple_etag = None
                action.mapping.last_written_hash = event_hash(to_write)
                action.mapping.generation += 1
                if action.mapping.google_event_id:
                    try:
                        stamped = google_cal.stamp_apple_link(
                            google_refresh,
                            google_client_id,
                            google_client_secret,
                            action.mapping.google_event_id,
                            apple_uid=action.mapping.apple_uid,
                            calendar_href=action.mapping.apple_calendar_href,
                        )
                        action.mapping.google_etag = stamped.get("etag") or action.mapping.google_etag
                    except Exception as exc:
                        if not google_cal.is_nonfatal_google_write_error(exc):
                            print(
                                f"worker: skip stamp appleUid on {action.mapping.google_event_id}: {exc}"
                            )
                store.upsert_mapping(user_id, action.mapping)
        elif action.type == "delete_apple" and action.mapping:
            if action.extra.get("delete_remote", "1") != "0":
                icloud.delete_event(
                    apple_id,
                    app_password,
                    action.mapping.apple_calendar_href,
                    action.mapping.apple_uid,
                )
            store.add_tombstone(
                user_id,
                apple_uid=action.mapping.apple_uid,
                google_event_id=action.mapping.google_event_id,
            )
            store.delete_mapping(user_id, action.mapping.apple_uid, action.mapping.apple_calendar_href)
    store.mark_sync(user_id)
    return counts


def _hash_until_exdates_applied(event: NormalizedEvent) -> str:
    """Hash that omits EXDATEs until Google instance cancels succeed (allows retry)."""
    if not event.exdates:
        return event_hash(event)
    return event_hash(NormalizedEvent(**{**event.__dict__, "exdates": ()}))


def _finalize_exdate_hash(
    store: Store,
    user_id: str,
    mapping: EventMapping,
    event: NormalizedEvent,
    applied: int,
) -> None:
    """Commit full content hash only when every EXDATE is applied on Google."""
    if not event.exdates:
        return
    if applied < len(event.exdates):
        return
    mapping.last_written_hash = event_hash(event)
    store.upsert_mapping(user_id, mapping)


def _sync_exdates(
    google_refresh: str,
    google_client_id: str,
    google_client_secret: str,
    google_event_id: str,
    event: NormalizedEvent,
) -> tuple[int, int]:
    """Cancel Apple EXDATEs on Google and restore occurrences no longer skipped."""
    if not google_event_id or not event.rrule:
        return 0, 0
    return google_cal.sync_recurring_exdates(
        google_refresh,
        google_client_id,
        google_client_secret,
        google_event_id,
        event.exdates,
    )


def _refresh_mapping_google_etag(
    store: Store,
    user_id: str,
    mapping: EventMapping,
    google_refresh: str,
    google_client_id: str,
    google_client_secret: str,
) -> None:
    """Keep mapping.google_etag in sync after instance cancels mutate the series."""
    try:
        fresh = google_cal.get_event(
            google_refresh,
            google_client_id,
            google_client_secret,
            mapping.google_event_id,
        )
    except Exception as exc:
        print(f"worker: skip etag refresh for {mapping.google_event_id}: {exc}")
        return
    etag = fresh.get("etag")
    if not etag:
        return
    mapping.google_etag = etag
    store.upsert_mapping(user_id, mapping)


def _update_or_recreate_google(
    store: Store,
    user_id: str,
    action: SyncAction,
    google_refresh: str,
    google_client_id: str,
    google_client_secret: str,
) -> bool:
    """Patch Google; if the mapped event was deleted (410/404), honor delete (do not recreate).

    Returns False when the mapping was dropped (Google already gone).
    """
    assert action.event is not None and action.mapping is not None
    try:
        updated = google_cal.update_event(
            google_refresh,
            google_client_id,
            google_client_secret,
            action.mapping.google_event_id,
            action.event,
        )
    except Exception as exc:
        if google_cal.is_nonfatal_google_write_error(exc):
            raise
        if not google_cal.is_resource_gone(exc):
            raise
        # Google already deleted it — tombstone and drop the link instead of resurrecting.
        store.add_tombstone(
            user_id,
            apple_uid=action.mapping.apple_uid,
            google_event_id=action.mapping.google_event_id,
        )
        store.delete_mapping(user_id, action.mapping.apple_uid, action.mapping.apple_calendar_href)
        return False

    action.mapping.google_etag = updated.get("etag")
    action.mapping.apple_etag = action.event.etag
    # Defer EXDATE inclusion until cancels succeed so failed cancels retry.
    action.mapping.last_written_hash = _hash_until_exdates_applied(action.event)
    action.mapping.generation += 1
    store.upsert_mapping(user_id, action.mapping)
    return True


def run_user_sync(store: Store, user_id: str, google_client_id: str, google_client_secret: str) -> dict:
    lock = _lock_for(user_id)
    if not lock.acquire(blocking=False):
        return {
            "actions": 0,
            "counts": {},
            "skipped": True,
            "status": "skipped",
            "synced_at": datetime.now(timezone.utc).isoformat(),
        }
    try:
        apple_id, app_password = store.icloud_password(user_id)
        google_refresh = store.google_refresh_token(user_id)
        calendars = [c for c in store.list_calendars(user_id) if c.get("enabled")]
        default_href = next(
            (c["href"] for c in calendars if c.get("is_default")),
            calendars[0]["href"] if calendars else "",
        )
        writable = {c["href"] for c in calendars if c.get("writable")}
        apple_events = icloud.list_events(apple_id, app_password, calendars)
        google_events = google_cal.list_primary_events(google_refresh, google_client_id, google_client_secret)
        mappings = store.list_mappings(user_id)
        tombstoned_apple, tombstoned_google = store.list_tombstones(user_id)
        from calbridge.engine import reconcile

        actions = reconcile(
            apple_events,
            google_events,
            mappings,
            default_href,
            writable,
            tombstoned_apple_uids=tombstoned_apple,
            tombstoned_google_ids=tombstoned_google,
        )
        counts = apply_actions(
            store,
            user_id,
            actions,
            apple_id,
            app_password,
            google_refresh,
            google_client_id,
            google_client_secret,
        )
        return {
            "actions": len(actions),
            "counts": counts,
            "skipped": False,
            "synced_at": datetime.now(timezone.utc).isoformat(),
        }
    finally:
        lock.release()
