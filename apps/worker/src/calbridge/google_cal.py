from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from calbridge.mapper import DEFAULT_EVENT_TIMEZONE, google_to_normalized, normalized_to_google
from calbridge.models import NormalizedEvent

SCOPES = ["https://www.googleapis.com/auth/calendar.events"]


def is_resource_gone(exc: BaseException) -> bool:
    """True when Google says the calendar event was already deleted (404/410)."""
    status = getattr(exc, "status_code", None)
    if status is None:
        status = getattr(getattr(exc, "resp", None), "status", None)
    try:
        return int(status or 0) in {404, 410}
    except (TypeError, ValueError):
        return False


def is_nonfatal_google_write_error(exc: BaseException) -> bool:
    """True for Google 400s we should skip instead of failing the whole sync."""
    status = getattr(exc, "status_code", None)
    if status is None:
        status = getattr(getattr(exc, "resp", None), "status", None)
    try:
        if int(status or 0) != 400:
            return False
    except (TypeError, ValueError):
        return False
    text = str(exc).lower()
    needles = (
        "eventtyperestriction",
        "private extended properties",
        "invalid start time",
        "invalid end time",
        "birthday",
    )
    return any(n in text for n in needles)


def is_importable_google_item(item: dict[str, Any]) -> bool:
    """False for cancelled stubs and other list rows that must not sync to Apple.

    Google still returns cancelled recurring exceptions with ``showDeleted=False``.
    Those rows often have ``status=cancelled`` and no ``start``/``end`` — only
    ``originalStartTime``. Importing them invented blank zero-duration Apple events.
    """
    if not item or not item.get("id"):
        return False
    if str(item.get("status") or "").lower() == "cancelled":
        return False
    start = item.get("start") or {}
    if not isinstance(start, dict):
        return False
    return bool(start.get("date") or start.get("dateTime"))


def _service(refresh_token: str, client_id: str, client_secret: str):
    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=client_id,
        client_secret=client_secret,
        scopes=SCOPES,
    )
    creds.refresh(Request())
    return build("calendar", "v3", credentials=creds, cache_discovery=False)


def list_primary_events(refresh_token: str, client_id: str, client_secret: str) -> list[NormalizedEvent]:
    service = _service(refresh_token, client_id, client_secret)
    events: list[NormalizedEvent] = []
    page_token = None
    while True:
        response = (
            service.events()
            .list(
                calendarId="primary",
                pageToken=page_token,
                singleEvents=False,
                showDeleted=False,
                maxResults=250,
            )
            .execute()
        )
        for item in response.get("items", []):
            if not is_importable_google_item(item):
                continue
            normalized = google_to_normalized(item, "primary")
            if normalized is not None:
                events.append(normalized)
        page_token = response.get("nextPageToken")
        if not page_token:
            break
    return events


def create_event(refresh_token: str, client_id: str, client_secret: str, event: NormalizedEvent) -> dict[str, Any]:
    service = _service(refresh_token, client_id, client_secret)
    body = normalized_to_google(event)
    return service.events().insert(calendarId="primary", body=body).execute()


def update_event(
    refresh_token: str,
    client_id: str,
    client_secret: str,
    google_event_id: str,
    event: NormalizedEvent,
) -> dict[str, Any]:
    service = _service(refresh_token, client_id, client_secret)
    body = normalized_to_google(event)
    return service.events().patch(calendarId="primary", eventId=google_event_id, body=body).execute()


def stamp_apple_link_body(*, apple_uid: str, calendar_href: str) -> dict[str, Any]:
    """Private-props-only PATCH body for linking a Google event to an Apple UID.

    Must not include summary/start/recurrence: a full ``normalized_to_google`` patch
    would replace Google's recurrence array and wipe existing EXDATE exclusions.
    """
    return {
        "extendedProperties": {
            "private": {
                "appleUid": apple_uid,
                "appleCalendarHref": calendar_href,
                "syncOrigin": "daybridge",
            }
        }
    }


def stamp_apple_link(
    refresh_token: str,
    client_id: str,
    client_secret: str,
    google_event_id: str,
    *,
    apple_uid: str,
    calendar_href: str,
) -> dict[str, Any]:
    """Attach Daybridge appleUid private props without rewriting event content."""
    service = _service(refresh_token, client_id, client_secret)
    body = stamp_apple_link_body(apple_uid=apple_uid, calendar_href=calendar_href)
    return service.events().patch(calendarId="primary", eventId=google_event_id, body=body).execute()


def delete_event(refresh_token: str, client_id: str, client_secret: str, google_event_id: str) -> None:
    service = _service(refresh_token, client_id, client_secret)
    service.events().delete(calendarId="primary", eventId=google_event_id).execute()


def get_event(
    refresh_token: str,
    client_id: str,
    client_secret: str,
    google_event_id: str,
) -> dict[str, Any]:
    """Fetch one Google Calendar event (master or instance) by id."""
    service = _service(refresh_token, client_id, client_secret)
    return service.events().get(calendarId="primary", eventId=google_event_id).execute()


def _occurrence_local_datetime(value: datetime) -> datetime:
    """Normalize an occurrence timestamp for Google instance-id conversion.

    iCloud sometimes labels EXDATE/DTSTART with fixed offsets like ``UTC+01:00``.
    Converting that offset to UTC shifts the wall clock and misses the Google
    instance id. Keep the wall clock and interpret it in the app local zone
    whenever tzinfo has no IANA key.
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=ZoneInfo(DEFAULT_EVENT_TIMEZONE))
    if getattr(value.tzinfo, "key", None):
        return value
    wall = value.replace(tzinfo=None)
    return wall.replace(tzinfo=ZoneInfo(DEFAULT_EVENT_TIMEZONE))


def google_instance_id(master_id: str, original_start: datetime | date) -> str:
    """Build the Google Calendar instance id for one occurrence of a series.

    Format: ``{recurringEventId}_{YYYYMMDDTHHMMSSZ}`` for timed events, or
    ``{recurringEventId}_{YYYYMMDD}`` for all-day events. The timestamp is the
    occurrence's original start converted to UTC.
    """
    if isinstance(original_start, datetime):
        value = _occurrence_local_datetime(original_start)
        utc = value.astimezone(timezone.utc)
        return f"{master_id}_{utc.strftime('%Y%m%dT%H%M%SZ')}"
    return f"{master_id}_{original_start.strftime('%Y%m%d')}"


def cancel_recurring_exdates(
    refresh_token: str,
    client_id: str,
    client_secret: str,
    master_event_id: str,
    exdates: tuple[datetime | date, ...] | list[datetime | date],
) -> int:
    """Cancel Google instances matching Apple EXDATE values.

    Returns how many EXDATEs are in the desired state (newly deleted or already
    absent). Hard failures are skipped and do not count, so callers can retry
    when the return value is less than ``len(exdates)``.
    """
    if not master_event_id or not exdates:
        return 0
    service = _service(refresh_token, client_id, client_secret)
    applied = 0
    for exdate in exdates:
        instance_id = google_instance_id(master_event_id, exdate)
        try:
            service.events().delete(calendarId="primary", eventId=instance_id).execute()
            applied += 1
        except Exception as exc:
            if is_resource_gone(exc):
                applied += 1
                continue
            # Already cancelled instances can 410; other 404s are fine to skip.
            status = getattr(exc, "status_code", None)
            if status is None:
                status = getattr(getattr(exc, "resp", None), "status", None)
            try:
                if int(status or 0) in {404, 410}:
                    applied += 1
                    continue
            except (TypeError, ValueError):
                pass
            print(f"worker: skip cancel instance {instance_id}: {exc}")
    return applied


def sync_recurring_exdates(
    refresh_token: str,
    client_id: str,
    client_secret: str,
    master_event_id: str,
    exdates: tuple[datetime | date, ...] | list[datetime | date],
) -> tuple[int, int]:
    """Apply Apple EXDATEs on Google: cancel current skips and restore removed ones.

    Returns ``(cancelled_or_already_gone, restored)``.
    """
    if not master_event_id:
        return 0, 0
    cancelled = cancel_recurring_exdates(
        refresh_token, client_id, client_secret, master_event_id, exdates
    )
    restored = restore_cancelled_instances_except(
        refresh_token, client_id, client_secret, master_event_id, exdates
    )
    return cancelled, restored


def restore_cancelled_instances_except(
    refresh_token: str,
    client_id: str,
    client_secret: str,
    master_event_id: str,
    exdates: tuple[datetime | date, ...] | list[datetime | date],
) -> int:
    """Re-confirm cancelled instances that are no longer in Apple's EXDATE list."""
    keep_ids = {google_instance_id(master_event_id, value) for value in exdates}
    service = _service(refresh_token, client_id, client_secret)
    time_min = (datetime.now(timezone.utc) - timedelta(days=90)).isoformat().replace("+00:00", "Z")
    time_max = (datetime.now(timezone.utc) + timedelta(days=548)).isoformat().replace("+00:00", "Z")
    restored = 0
    page_token: str | None = None
    while True:
        request: dict[str, Any] = {
            "calendarId": "primary",
            "eventId": master_event_id,
            "timeMin": time_min,
            "timeMax": time_max,
            "showDeleted": True,
            "maxResults": 250,
        }
        if page_token:
            request["pageToken"] = page_token
        try:
            response = service.events().instances(**request).execute()
        except Exception as exc:
            print(f"worker: skip list instances for {master_event_id}: {exc}")
            break
        for item in response.get("items") or []:
            if str(item.get("status") or "").lower() != "cancelled":
                continue
            instance_id = str(item.get("id") or "")
            if not instance_id or instance_id in keep_ids:
                continue
            try:
                service.events().patch(
                    calendarId="primary",
                    eventId=instance_id,
                    body={"status": "confirmed"},
                ).execute()
                restored += 1
            except Exception as exc:
                if is_resource_gone(exc):
                    continue
                print(f"worker: skip restore instance {instance_id}: {exc}")
        page_token = response.get("nextPageToken")
        if not page_token:
            break
    return restored


def watch_primary(
    refresh_token: str,
    client_id: str,
    client_secret: str,
    *,
    webhook_url: str,
    channel_id: str,
    token: str | None = None,
) -> dict[str, Any]:
    """Start a push notification channel for the primary calendar events feed.

    Returns a dict with at least id, resourceId, and expiration from Google's
    events().watch response.
    """
    service = _service(refresh_token, client_id, client_secret)
    body: dict[str, Any] = {
        "id": channel_id,
        "type": "webhook",
        "address": webhook_url,
    }
    if token is not None:
        body["token"] = token
    response = service.events().watch(calendarId="primary", body=body).execute()
    return {
        "id": response["id"],
        "resourceId": response["resourceId"],
        "expiration": response["expiration"],
    }


def stop_channel(
    refresh_token: str,
    client_id: str,
    client_secret: str,
    *,
    channel_id: str,
    resource_id: str,
) -> None:
    """Stop a previously created push notification channel."""
    service = _service(refresh_token, client_id, client_secret)
    service.channels().stop(body={"id": channel_id, "resourceId": resource_id}).execute()
