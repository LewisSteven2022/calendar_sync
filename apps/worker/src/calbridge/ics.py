from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from icalendar import Calendar, Event, vDDDTypes

from calbridge.mapper import DEFAULT_EVENT_TIMEZONE
from calbridge.models import NormalizedEvent


def ics_to_normalized(raw: str | bytes, calendar_href: str, etag: str | None, writable: bool) -> NormalizedEvent | None:
    calendar = Calendar.from_ical(raw)
    vevent = None
    for component in calendar.walk("VEVENT"):
        vevent = component
        break
    if vevent is None:
        return None
    uid = str(vevent.get("uid") or uuid4())
    dtstart = _unwrap(vevent.get("dtstart"))
    dtend = _unwrap(vevent.get("dtend"))
    all_day = isinstance(dtstart, date) and not isinstance(dtstart, datetime)
    if dtend is None and dtstart is not None:
        dtend = dtstart + (timedelta(days=1) if all_day else timedelta(hours=1))
    rrule = None
    if vevent.get("rrule"):
        rrule = vevent.get("rrule").to_ical().decode("utf-8")
    updated = _unwrap(vevent.get("last-modified") or vevent.get("dtstamp"))
    if isinstance(updated, datetime) and updated.tzinfo is None:
        updated = updated.replace(tzinfo=timezone.utc)
    if not isinstance(updated, datetime):
        updated = None
    return NormalizedEvent(
        uid=uid,
        calendar_href=calendar_href,
        summary=str(vevent.get("summary") or ""),
        description=str(vevent.get("description") or ""),
        location=str(vevent.get("location") or ""),
        start=dtstart or datetime.now(timezone.utc),
        end=dtend or datetime.now(timezone.utc),
        all_day=all_day,
        rrule=rrule,
        etag=etag,
        updated=updated,
        origin="apple",
        writable=writable,
        exdates=tuple(_parse_exdates(vevent)),
    )


def normalized_to_ics(event: NormalizedEvent) -> str:
    calendar = Calendar()
    calendar.add("prodid", "-//Daybridge//EN")
    calendar.add("version", "2.0")
    vevent = Event()
    vevent.add("uid", event.uid if not event.uid.startswith("google:") else str(uuid4()))
    vevent.add("summary", event.summary)
    if event.description:
        vevent.add("description", event.description)
    if event.location:
        vevent.add("location", event.location)
    vevent.add("dtstart", event.start)
    vevent.add("dtend", event.end)
    if event.rrule:
        vevent.add("rrule", event.rrule)
    for exdate in event.exdates:
        vevent.add("exdate", exdate)
    vevent.add("dtstamp", datetime.now(timezone.utc))
    calendar.add_component(vevent)
    return calendar.to_ical().decode("utf-8")


def _parse_exdates(vevent: Any) -> list[datetime | date]:
    """Collect every EXDATE occurrence from an Apple/iCloud VEVENT."""
    out: list[datetime | date] = []
    raw = vevent.get("exdate")
    if raw is None:
        return out
    props = raw if isinstance(raw, list) else [raw]
    for prop in props:
        dts = getattr(prop, "dts", None)
        if dts is None:
            value = _unwrap(prop)
            if value is not None:
                out.append(value)
            continue
        for item in dts:
            value = _unwrap(item)
            if value is not None:
                out.append(value)
    return out


def _unwrap(value: Any) -> datetime | date | None:
    if value is None:
        return None
    if isinstance(value, vDDDTypes):
        value = value.dt
    if isinstance(value, datetime):
        if value.tzinfo is None:
            # Floating iCloud times: treat as Steve's local zone, not UTC.
            return value.replace(tzinfo=ZoneInfo(DEFAULT_EVENT_TIMEZONE))
        # Fixed offsets (e.g. TZID="UTC+01:00") lack an IANA key — keep wall clock.
        if not getattr(value.tzinfo, "key", None):
            wall = value.replace(tzinfo=None)
            return wall.replace(tzinfo=ZoneInfo(DEFAULT_EVENT_TIMEZONE))
    return value
