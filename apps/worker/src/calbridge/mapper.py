from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from calbridge.models import NormalizedEvent

# Fallback when Apple/iCloud emits floating times or a fixed offset with no IANA key.
DEFAULT_EVENT_TIMEZONE = "Europe/Jersey"


def event_hash(event: NormalizedEvent) -> str:
    payload = {
        "summary": event.summary,
        "description": event.description,
        "location": event.location,
        "start": _stamp(event.start),
        "end": _stamp(event.end),
        "all_day": event.all_day,
        "rrule": event.rrule or "",
        "exdates": [_stamp(value) for value in event.exdates],
    }
    raw = json.dumps(payload, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _stamp(value: datetime | date) -> str:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat()
    return value.isoformat()


def newer(left: datetime | None, right: datetime | None) -> bool:
    if left is None:
        return False
    if right is None:
        return True
    if left.tzinfo is None:
        left = left.replace(tzinfo=timezone.utc)
    if right.tzinfo is None:
        right = right.replace(tzinfo=timezone.utc)
    return left > right


def google_to_normalized(item: dict[str, Any], calendar_href: str) -> NormalizedEvent | None:
    """Normalize a Google Calendar resource, or ``None`` when it has no usable start.

    Missing start/end used to fall back to ``datetime.now()``, which turned cancelled
    recurring exceptions into blank zero-duration events that Daybridge wrote to Apple.
    """
    start_block = item.get("start") or {}
    if not isinstance(start_block, dict) or not (start_block.get("date") or start_block.get("dateTime")):
        return None
    start, all_day = _google_when(start_block)
    end_block = item.get("end") or {}
    if isinstance(end_block, dict) and (end_block.get("date") or end_block.get("dateTime")):
        end, _ = _google_when(end_block)
    else:
        # Google timed events always include end; all-day exclusive end defaults to +1 day.
        end = start + timedelta(days=1) if all_day else start + timedelta(hours=1)
    private = ((item.get("extendedProperties") or {}).get("private") or {})
    uid = private.get("appleUid") or f"google:{item.get('id')}"
    href = private.get("appleCalendarHref") or calendar_href
    updated = _parse_google_dt(item.get("updated"))
    recurrence = item.get("recurrence") or []
    rrule = None
    for line in recurrence:
        if str(line).upper().startswith("RRULE:"):
            rrule = str(line).split(":", 1)[1]
            break
    return NormalizedEvent(
        uid=uid,
        calendar_href=href,
        summary=item.get("summary") or "",
        description=item.get("description") or "",
        location=item.get("location") or "",
        start=start,
        end=end,
        all_day=all_day,
        rrule=rrule,
        etag=item.get("etag"),
        updated=updated,
        origin="google" if uid.startswith("google:") else "apple",
        google_event_id=item.get("id"),
        writable=True,
        google_event_type=item.get("eventType") or "default",
        exdates=(),
    )


def normalized_to_google(event: NormalizedEvent) -> dict[str, Any]:
    event = ensure_google_time_order(event)
    body: dict[str, Any] = {
        "summary": event.summary,
        "description": event.description,
        "location": event.location,
        "extendedProperties": {
            "private": {
                "appleUid": event.uid,
                "appleCalendarHref": event.calendar_href,
                "syncOrigin": "daybridge",
            }
        },
    }
    if event.all_day:
        start_date = event.start if isinstance(event.start, date) and not isinstance(event.start, datetime) else event.start.date()
        end_date = event.end if isinstance(event.end, date) and not isinstance(event.end, datetime) else event.end.date()
        body["start"] = {"date": start_date.isoformat()}
        body["end"] = {"date": end_date.isoformat()}
    else:
        tz_name = event_timezone_name(event.start)
        body["start"] = google_timed_block(event.start, tz_name)
        body["end"] = google_timed_block(event.end, tz_name)
    if event.rrule:
        body["recurrence"] = [f"RRULE:{event.rrule}"]
    return body


# Google rejects private extendedProperties (and most writes) on these types.
# https://developers.google.com/workspace/calendar/api/guides/event-types
GOOGLE_WRITE_RESTRICTED_TYPES = frozenset(
    {
        "birthday",
        "focusTime",
        "outOfOffice",
        "workingLocation",
        "fromGmail",
    }
)


def google_writes_restricted(event: NormalizedEvent | None) -> bool:
    """True when Daybridge must not patch/insert this Google event with sync metadata."""
    if event is None:
        return False
    event_type = (event.google_event_type or "").strip() or "default"
    return event_type in GOOGLE_WRITE_RESTRICTED_TYPES


def ensure_google_time_order(event: NormalizedEvent) -> NormalizedEvent:
    """Guarantee end > start so Google does not return 'Invalid start time'."""
    start, end = event.start, event.end
    if event.all_day:
        start_date = start if isinstance(start, date) and not isinstance(start, datetime) else start.date()
        end_date = end if isinstance(end, date) and not isinstance(end, datetime) else end.date()
        if end_date <= start_date:
            end_date = start_date + timedelta(days=1)
            return NormalizedEvent(**{**event.__dict__, "start": start_date, "end": end_date})
        return event
    if isinstance(start, datetime) and isinstance(end, datetime) and end <= start:
        return NormalizedEvent(**{**event.__dict__, "end": start + timedelta(hours=1)})
    return event


def event_timezone_name(value: datetime | date) -> str:
    """IANA zone for Google Calendar writes.

    Prefer an explicit ZoneInfo key on the timestamp; otherwise use Europe/Jersey
    so timed inserts never omit timeZone (Google 400: Missing time zone definition).
    """
    if isinstance(value, datetime) and value.tzinfo is not None:
        key = getattr(value.tzinfo, "key", None)
        if isinstance(key, str) and key:
            return key
    return DEFAULT_EVENT_TIMEZONE


def google_timed_block(value: datetime | date, tz_name: str | None = None) -> dict[str, str]:
    """Build a Google ``start``/``end`` object with dateTime + timeZone."""
    zone_name = tz_name or event_timezone_name(value)
    zone = ZoneInfo(zone_name)
    if isinstance(value, datetime):
        if value.tzinfo is None:
            local = value.replace(tzinfo=zone)
        else:
            local = value.astimezone(zone)
    else:
        local = datetime(value.year, value.month, value.day, tzinfo=zone)
    return {
        "dateTime": local.isoformat(timespec="seconds"),
        "timeZone": zone_name,
    }


def _google_when(block: dict[str, Any]) -> tuple[datetime | date, bool]:
    if block.get("date"):
        return date.fromisoformat(block["date"]), True
    raw = block.get("dateTime")
    if not raw:
        raise ValueError("Google event is missing start/end dateTime")
    parsed = _parse_google_dt(raw, block.get("timeZone"))
    if parsed is None:
        raise ValueError(f"Google event has unparseable dateTime: {raw!r}")
    return parsed, False


def _parse_google_dt(raw: str | None, time_zone: str | None = None) -> datetime | None:
    if not raw:
        return None
    text = raw.replace("Z", "+00:00")
    try:
        value = datetime.fromisoformat(text)
    except ValueError:
        return None
    if value.tzinfo is None:
        zone_name = time_zone or DEFAULT_EVENT_TIMEZONE
        try:
            value = value.replace(tzinfo=ZoneInfo(zone_name))
        except Exception:
            value = value.replace(tzinfo=ZoneInfo(DEFAULT_EVENT_TIMEZONE))
    return value
