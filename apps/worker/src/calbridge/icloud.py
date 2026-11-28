from __future__ import annotations

from datetime import datetime, timedelta, timezone

from caldav import DAVClient
from caldav.lib.error import AuthorizationError, DAVError

from calbridge.ics import ics_to_normalized, normalized_to_ics
from calbridge.models import NormalizedEvent

ICLOUD_URL = "https://caldav.icloud.com/"


class ICloudError(Exception):
    pass


def discover_calendars(apple_id: str, app_password: str) -> list[dict]:
    try:
        client = DAVClient(url=ICLOUD_URL, username=apple_id, password=app_password)
        principal = client.principal()
        calendars = principal.calendars()
    except AuthorizationError as exc:
        raise ICloudError("iCloud rejected those credentials. Use an app-specific password, not your Apple ID password.") from exc
    except DAVError as exc:
        raise ICloudError(f"Could not list iCloud calendars: {exc}") from exc

    out: list[dict] = []
    for calendar in calendars:
        name = calendar.get_display_name() or calendar.url
        writable = True
        try:
            props = calendar.get_properties(["{DAV:}current-user-privilege-set"])
            blob = str(props).lower()
            writable = "write" in blob or "bind" in blob or "all" in blob
        except Exception:
            writable = True
        href = str(calendar.url)
        if "inbox" in href.lower() or "outbox" in href.lower() or "notification" in href.lower():
            continue
        out.append({"href": href, "display_name": str(name), "writable": writable})
    return out


def list_events(
    apple_id: str,
    app_password: str,
    calendars: list[dict],
    window_start: datetime | None = None,
    window_end: datetime | None = None,
) -> list[NormalizedEvent]:
    start = window_start or datetime.now(timezone.utc) - timedelta(days=90)
    end = window_end or datetime.now(timezone.utc) + timedelta(days=548)
    client = DAVClient(url=ICLOUD_URL, username=apple_id, password=app_password)
    events: list[NormalizedEvent] = []
    for meta in calendars:
        calendar = client.calendar(url=meta["href"])
        try:
            results = calendar.search(start=start, end=end, event=True, expand=False)
        except Exception:
            results = calendar.events()
        for item in results:
            raw = item.data
            if not raw:
                continue
            etag = None
            try:
                etag = str(item.icalendar_instance.get("etag") or "") or None
            except Exception:
                etag = None
            parsed = ics_to_normalized(raw, meta["href"], etag, bool(meta.get("writable", True)))
            if parsed:
                events.append(parsed)
    return events


def put_event(apple_id: str, app_password: str, calendar_href: str, event: NormalizedEvent) -> str:
    client = DAVClient(url=ICLOUD_URL, username=apple_id, password=app_password)
    calendar = client.calendar(url=calendar_href)
    ics = normalized_to_ics(event)
    saved = calendar.save_event(ics)
    return str(saved.url)


def delete_event(apple_id: str, app_password: str, calendar_href: str, uid: str) -> None:
    client = DAVClient(url=ICLOUD_URL, username=apple_id, password=app_password)
    calendar = client.calendar(url=calendar_href)
    for item in calendar.events():
        raw = item.data or ""
        if uid in raw:
            item.delete()
            return
