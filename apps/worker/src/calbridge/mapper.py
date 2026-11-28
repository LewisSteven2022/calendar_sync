from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from typing import Any

from calbridge.models import NormalizedEvent


def event_hash(event: NormalizedEvent) -> str:
    payload = {
        "summary": event.summary,
        "description": event.description,
        "location": event.location,
        "start": _stamp(event.start),
        "end": _stamp(event.end),
        "all_day": event.all_day,
        "rrule": event.rrule or "",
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


def google_to_normalized(item: dict[str, Any], calendar_href: str) -> NormalizedEvent:
    start, all_day = _google_when(item.get("start") or {})
    end, _ = _google_when(item.get("end") or {})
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
    )


def normalized_to_google(event: NormalizedEvent) -> dict[str, Any]:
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
        body["start"] = {"dateTime": _stamp(event.start)}
        body["end"] = {"dateTime": _stamp(event.end)}
    if event.rrule:
        body["recurrence"] = [f"RRULE:{event.rrule}"]
    return body


def _google_when(block: dict[str, Any]) -> tuple[datetime | date, bool]:
    if block.get("date"):
        return date.fromisoformat(block["date"]), True
    raw = block.get("dateTime")
    if not raw:
        return datetime.now(timezone.utc), False
    return _parse_google_dt(raw) or datetime.now(timezone.utc), False


def _parse_google_dt(raw: str | None) -> datetime | None:
    if not raw:
        return None
    text = raw.replace("Z", "+00:00")
    try:
        value = datetime.fromisoformat(text)
    except ValueError:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value
