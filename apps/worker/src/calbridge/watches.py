"""Google Calendar push channel ensure/renew helpers."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from calbridge import google_cal
from calbridge.store import Store


def _expiration_iso(raw: str | int | float | None) -> str:
    """Google returns expiration as epoch milliseconds string."""
    if raw is None:
        return datetime.now(timezone.utc).isoformat()
    try:
        ms = int(raw)
        return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat()
    except (TypeError, ValueError):
        return str(raw)


def ensure_google_watch(
    store: Store,
    user_id: str,
    *,
    google_client_id: str,
    google_client_secret: str,
    webhook_url: str,
) -> dict[str, Any] | None:
    """Create or replace a watch channel for the user's primary Google calendar."""
    if not webhook_url:
        return None
    refresh = store.google_refresh_token(user_id)
    row = store.get_connection(user_id) or {}
    old_channel = row.get("google_watch_channel_id")
    old_resource = row.get("google_watch_resource_id")
    if old_channel and old_resource:
        try:
            google_cal.stop_channel(
                refresh,
                google_client_id,
                google_client_secret,
                channel_id=str(old_channel),
                resource_id=str(old_resource),
            )
        except Exception as exc:
            print(f"worker: stop old google watch for {user_id}: {exc}")

    channel_id = str(uuid4())
    channel = google_cal.watch_primary(
        refresh,
        google_client_id,
        google_client_secret,
        webhook_url=webhook_url.rstrip("/") + "/google/push",
        channel_id=channel_id,
    )
    store.save_google_watch(
        user_id,
        channel_id=str(channel["id"]),
        resource_id=str(channel["resourceId"]),
        expires_at=_expiration_iso(channel.get("expiration")),
    )
    return channel


def renew_due_watches(
    store: Store,
    *,
    google_client_id: str,
    google_client_secret: str,
    webhook_url: str,
    limit: int = 20,
) -> int:
    if not webhook_url:
        return 0
    renewed = 0
    for row in store.users_needing_watch_renewal(within_seconds=3600)[:limit]:
        user_id = str(row["user_id"])
        try:
            ensure_google_watch(
                store,
                user_id,
                google_client_id=google_client_id,
                google_client_secret=google_client_secret,
                webhook_url=webhook_url,
            )
            renewed += 1
        except Exception as exc:
            print(f"worker: renew google watch failed for {user_id}: {exc}")
    return renewed
