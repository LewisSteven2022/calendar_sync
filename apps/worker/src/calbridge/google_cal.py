from __future__ import annotations

from typing import Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from calbridge.mapper import google_to_normalized, normalized_to_google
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


def delete_event(refresh_token: str, client_id: str, client_secret: str, google_event_id: str) -> None:
    service = _service(refresh_token, client_id, client_secret)
    service.events().delete(calendarId="primary", eventId=google_event_id).execute()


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
