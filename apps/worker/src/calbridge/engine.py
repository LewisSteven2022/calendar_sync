from __future__ import annotations

from calbridge.mapper import event_hash, google_writes_restricted, newer
from calbridge.models import EventMapping, NormalizedEvent, SyncAction


def reconcile(
    apple_events: list[NormalizedEvent],
    google_events: list[NormalizedEvent],
    mappings: list[EventMapping],
    default_calendar_href: str,
    writable_hrefs: set[str],
    *,
    tombstoned_apple_uids: set[str] | None = None,
    tombstoned_google_ids: set[str] | None = None,
) -> list[SyncAction]:
    blocked_apple = tombstoned_apple_uids or set()
    blocked_google = tombstoned_google_ids or set()
    maps_by_uid = {(m.apple_uid, m.apple_calendar_href): m for m in mappings}
    maps_by_google = {m.google_event_id: m for m in mappings}
    apple_by_key = {(e.uid, e.calendar_href): e for e in apple_events}
    google_by_id = {e.google_event_id: e for e in google_events if e.google_event_id}
    # Google events stamped with private appleUid surface that as NormalizedEvent.uid.
    # Prefer the mapped google id when several copies share the same Apple UID.
    google_by_apple_uid: dict[str, NormalizedEvent] = {}
    for event in google_events:
        if not event.google_event_id or event.uid.startswith("google:"):
            continue
        existing = google_by_apple_uid.get(event.uid)
        mapped = maps_by_google.get(event.google_event_id)
        if existing is None or (mapped and mapped.apple_uid == event.uid):
            google_by_apple_uid[event.uid] = event

    actions: list[SyncAction] = []
    seen_google: set[str] = set()

    for event in apple_events:
        key = (event.uid, event.calendar_href)
        if event.uid in blocked_apple:
            continue
        mapping = maps_by_uid.get(key)
        if mapping is None:
            adopted = _adopt_google(event, google_by_apple_uid.get(event.uid))
            if adopted is not None:
                actions.append(adopted)
                if adopted.mapping:
                    seen_google.add(adopted.mapping.google_event_id)
                continue
            actions.append(
                SyncAction(
                    type="create_google",
                    event=event,
                    mapping=None,
                    reason="new_apple_event",
                )
            )
            continue
        google_event = google_by_id.get(mapping.google_event_id)
        if google_event is None:
            adopted = _adopt_google(
                event,
                google_by_apple_uid.get(event.uid),
                mapping=mapping,
                reason="google_missing_adopt",
            )
            if adopted is not None:
                actions.append(adopted)
                if adopted.mapping:
                    seen_google.add(adopted.mapping.google_event_id)
                continue
            # Honor Google-side delete: mirror to Apple when writable, never recreate.
            actions.append(
                SyncAction(
                    type="delete_apple",
                    event=None,
                    mapping=mapping,
                    reason="google_deleted",
                    extra={
                        "apple_uid": mapping.apple_uid,
                        "calendar_href": mapping.apple_calendar_href,
                        "delete_remote": "1" if event.calendar_href in writable_hrefs else "0",
                    },
                )
            )
            continue
        seen_google.add(mapping.google_event_id)
        # Birthday / OOO / focus events reject Daybridge private props — never patch them.
        if google_writes_restricted(google_event):
            continue
        hashed = event_hash(event)
        if mapping.last_written_hash and hashed == mapping.last_written_hash:
            if mapping.google_etag and google_event.etag == mapping.google_etag:
                continue
        if mapping.apple_etag and event.etag == mapping.apple_etag:
            if _google_changed(mapping, google_event) and event.calendar_href in writable_hrefs:
                actions.append(
                    SyncAction(
                        type="update_apple",
                        event=_with_calendar(google_event, event.calendar_href),
                        mapping=mapping,
                        reason="google_newer",
                    )
                )
            continue
        if _google_changed(mapping, google_event) and newer(google_event.updated, event.updated):
            if event.calendar_href in writable_hrefs:
                actions.append(
                    SyncAction(
                        type="update_apple",
                        event=_with_calendar(google_event, event.calendar_href),
                        mapping=mapping,
                        reason="conflict_google_wins",
                    )
                )
            continue
        actions.append(
            SyncAction(
                type="update_google",
                event=event,
                mapping=mapping,
                reason="apple_changed",
            )
        )

    for google_event in google_events:
        gid = google_event.google_event_id
        if not gid or gid in seen_google:
            continue
        mapping = maps_by_google.get(gid)
        if mapping:
            apple_event = apple_by_key.get((mapping.apple_uid, mapping.apple_calendar_href))
            if apple_event is None:
                if google_writes_restricted(google_event):
                    # Never delete Google-native birthday/OOO events; just forget the link.
                    continue
                if mapping.apple_calendar_href in writable_hrefs:
                    actions.append(
                        SyncAction(
                            type="delete_google",
                            event=google_event,
                            mapping=mapping,
                            reason="apple_deleted",
                        )
                    )
                continue
            continue
        if google_writes_restricted(google_event):
            # Leave Google-native birthday/OOO/etc. on Google only.
            continue
        if gid in blocked_google:
            continue
        if google_event.uid.startswith("google:") or not maps_by_uid.get(
            (google_event.uid, google_event.calendar_href)
        ):
            if not default_calendar_href:
                continue
            if google_event.uid in blocked_apple:
                continue
            actions.append(
                SyncAction(
                    type="create_apple",
                    event=_with_calendar(google_event, default_calendar_href),
                    mapping=None,
                    reason="new_google_event",
                    extra={"calendar_href": default_calendar_href},
                )
            )

    mapped_google_ids = {m.google_event_id for m in mappings}
    present_google = {e.google_event_id for e in google_events if e.google_event_id}
    present_apple = {(e.uid, e.calendar_href) for e in apple_events}
    for mapping in mappings:
        if mapping.google_event_id in present_google:
            continue
        if (mapping.apple_uid, mapping.apple_calendar_href) in present_apple:
            continue
        if mapping.google_event_id in mapped_google_ids and mapping.apple_calendar_href in writable_hrefs:
            actions.append(
                SyncAction(
                    type="delete_apple",
                    event=None,
                    mapping=mapping,
                    reason="google_deleted",
                    extra={"apple_uid": mapping.apple_uid, "calendar_href": mapping.apple_calendar_href},
                )
            )
        elif mapping.google_event_id not in present_google:
            actions.append(
                SyncAction(
                    type="delete_google",
                    event=None,
                    mapping=mapping,
                    reason="apple_deleted",
                    extra={"google_event_id": mapping.google_event_id},
                )
            )

    return _dedupe(actions)


def _adopt_google(
    apple_event: NormalizedEvent,
    google_event: NormalizedEvent | None,
    *,
    mapping: EventMapping | None = None,
    reason: str = "adopt_existing_google",
) -> SyncAction | None:
    """Reuse an existing Google event stamped with this Apple UID instead of inserting another copy."""
    if google_event is None or not google_event.google_event_id:
        return None
    if google_writes_restricted(google_event):
        return None
    link = mapping or EventMapping(
        apple_uid=apple_event.uid,
        apple_calendar_href=apple_event.calendar_href,
        google_event_id=google_event.google_event_id,
        apple_etag=apple_event.etag,
        google_etag=google_event.etag,
        origin="apple",
        generation=1,
        last_written_hash=None,
    )
    if mapping is not None and mapping.google_event_id != google_event.google_event_id:
        link = EventMapping(
            apple_uid=mapping.apple_uid,
            apple_calendar_href=mapping.apple_calendar_href,
            google_event_id=google_event.google_event_id,
            apple_etag=mapping.apple_etag,
            google_etag=google_event.etag,
            origin=mapping.origin,
            generation=mapping.generation,
            last_written_hash=mapping.last_written_hash,
        )
    return SyncAction(
        type="update_google",
        event=apple_event,
        mapping=link,
        reason=reason,
    )


def _google_changed(mapping: EventMapping, google_event: NormalizedEvent) -> bool:
    if mapping.google_etag and google_event.etag:
        return google_event.etag != mapping.google_etag
    hashed = event_hash(google_event)
    return bool(mapping.last_written_hash and hashed != mapping.last_written_hash)


def _with_calendar(event: NormalizedEvent, href: str) -> NormalizedEvent:
    return NormalizedEvent(
        uid=event.uid if not event.uid.startswith("google:") else event.uid,
        calendar_href=href,
        summary=event.summary,
        description=event.description,
        location=event.location,
        start=event.start,
        end=event.end,
        all_day=event.all_day,
        rrule=event.rrule,
        etag=event.etag,
        updated=event.updated,
        origin=event.origin,
        google_event_id=event.google_event_id,
        writable=event.writable,
        google_event_type=event.google_event_type,
    )


def _dedupe(actions: list[SyncAction]) -> list[SyncAction]:
    seen: set[tuple[str, str]] = set()
    out: list[SyncAction] = []
    for action in actions:
        key = (
            action.type,
            (action.mapping.google_event_id if action.mapping else "")
            + "|"
            + (action.event.uid if action.event else action.extra.get("apple_uid", "")),
        )
        if key in seen:
            continue
        seen.add(key)
        out.append(action)
    return out
