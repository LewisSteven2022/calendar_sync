from __future__ import annotations

from typing import Any

from supabase import Client, create_client

from calbridge.crypto import decrypt_secret, encrypt_secret
from calbridge.models import EventMapping


class Store:
    def __init__(self, url: str, service_key: str, encryption_key: str):
        self.client: Client = create_client(url, service_key)
        self.encryption_key = encryption_key

    def upsert_connection(self, user_id: str, fields: dict[str, Any]) -> None:
        payload = {"user_id": user_id, **fields}
        self.client.table("connections").upsert(payload).execute()

    def get_connection(self, user_id: str) -> dict[str, Any] | None:
        result = self.client.table("connections").select("*").eq("user_id", user_id).limit(1).execute()
        rows = result.data or []
        return rows[0] if rows else None

    def set_google(self, user_id: str, refresh_token: str, email: str) -> None:
        enc = encrypt_secret(self.encryption_key, refresh_token)
        existing = self.get_connection(user_id)
        if existing:
            self.client.table("connections").update(
                {"google_refresh_token_enc": enc, "google_email": email}
            ).eq("user_id", user_id).execute()
            return
        self.upsert_connection(
            user_id,
            {"google_refresh_token_enc": enc, "google_email": email, "status": "onboarding"},
        )

    def set_icloud(self, user_id: str, apple_id: str, app_password: str) -> None:
        enc = encrypt_secret(self.encryption_key, app_password)
        existing = self.get_connection(user_id)
        if existing:
            self.client.table("connections").update(
                {"icloud_apple_id": apple_id, "icloud_password_enc": enc}
            ).eq("user_id", user_id).execute()
            return
        self.upsert_connection(
            user_id,
            {"icloud_apple_id": apple_id, "icloud_password_enc": enc, "status": "onboarding"},
        )

    def google_refresh_token(self, user_id: str) -> str:
        row = self.get_connection(user_id)
        if not row or not row.get("google_refresh_token_enc"):
            raise ValueError("Google is not connected")
        return decrypt_secret(self.encryption_key, row["google_refresh_token_enc"])

    def icloud_password(self, user_id: str) -> tuple[str, str]:
        row = self.get_connection(user_id)
        if not row or not row.get("icloud_password_enc") or not row.get("icloud_apple_id"):
            raise ValueError("iCloud is not connected")
        return row["icloud_apple_id"], decrypt_secret(self.encryption_key, row["icloud_password_enc"])

    def replace_calendars(self, user_id: str, calendars: list[dict], default_href: str | None) -> None:
        self.client.table("calendars").delete().eq("user_id", user_id).execute()
        rows = []
        for calendar in calendars:
            rows.append(
                {
                    "user_id": user_id,
                    "href": calendar["href"],
                    "display_name": calendar["display_name"],
                    "writable": calendar.get("writable", False),
                    "enabled": calendar.get("enabled", True),
                    "is_default": calendar["href"] == default_href,
                }
            )
        if rows:
            self.client.table("calendars").insert(rows).execute()
        from datetime import datetime, timezone

        self.client.table("connections").update(
            {
                "default_calendar_href": default_href,
                "status": "active",
                "last_error": None,
                "next_sync_at": datetime.now(timezone.utc).isoformat(),
            }
        ).eq("user_id", user_id).execute()

    def list_calendars(self, user_id: str) -> list[dict]:
        result = self.client.table("calendars").select("*").eq("user_id", user_id).execute()
        return result.data or []

    def list_mappings(self, user_id: str) -> list[EventMapping]:
        # PostgREST/Supabase defaults to max 1000 rows per response. Steve's
        # production map is already 3k+; truncating makes reconcile treat the
        # rest as new_apple_event and create_google every tick → stacked copies.
        page_size = 1000
        offset = 0
        out: list[EventMapping] = []
        while True:
            result = (
                self.client.table("event_map")
                .select("*")
                .eq("user_id", user_id)
                .range(offset, offset + page_size - 1)
                .execute()
            )
            rows = result.data or []
            for row in rows:
                out.append(
                    EventMapping(
                        apple_uid=row["apple_uid"],
                        apple_calendar_href=row["apple_calendar_href"],
                        google_event_id=row["google_event_id"],
                        apple_etag=row.get("apple_etag"),
                        google_etag=row.get("google_etag"),
                        origin=row["origin"],
                        generation=row.get("generation") or 1,
                        last_written_hash=row.get("last_written_hash"),
                    )
                )
            if len(rows) < page_size:
                break
            offset += page_size
        return out

    def upsert_mapping(self, user_id: str, mapping: EventMapping) -> None:
        self.client.table("event_map").upsert(
            {
                "user_id": user_id,
                "apple_uid": mapping.apple_uid,
                "apple_calendar_href": mapping.apple_calendar_href,
                "google_event_id": mapping.google_event_id,
                "apple_etag": mapping.apple_etag,
                "google_etag": mapping.google_etag,
                "origin": mapping.origin,
                "generation": mapping.generation,
                "last_written_hash": mapping.last_written_hash,
            },
            on_conflict="user_id,apple_uid,apple_calendar_href",
        ).execute()

    def delete_mapping(self, user_id: str, apple_uid: str, calendar_href: str) -> None:
        self.client.table("event_map").delete().eq("user_id", user_id).eq("apple_uid", apple_uid).eq(
            "apple_calendar_href", calendar_href
        ).execute()

    def add_tombstone(
        self,
        user_id: str,
        *,
        apple_uid: str | None = None,
        google_event_id: str | None = None,
    ) -> None:
        """Remember intentional deletes so sync does not resurrect them."""
        if not apple_uid and not google_event_id:
            return
        self.client.table("tombstones").insert(
            {
                "user_id": user_id,
                "apple_uid": apple_uid,
                "google_event_id": google_event_id,
            }
        ).execute()

    def list_tombstones(self, user_id: str) -> tuple[set[str], set[str]]:
        """Return (apple_uids, google_event_ids) that must not be recreated."""
        result = (
            self.client.table("tombstones")
            .select("apple_uid,google_event_id")
            .eq("user_id", user_id)
            .execute()
        )
        apple_uids: set[str] = set()
        google_ids: set[str] = set()
        for row in result.data or []:
            if row.get("apple_uid"):
                apple_uids.add(str(row["apple_uid"]))
            if row.get("google_event_id"):
                google_ids.add(str(row["google_event_id"]))
        return apple_uids, google_ids

    def mark_sync(self, user_id: str, error: str | None = None) -> None:
        from datetime import datetime, timedelta, timezone

        now = datetime.now(timezone.utc)
        fields: dict[str, Any] = {"last_sync_at": now.isoformat()}
        if error:
            fields["status"] = "error"
            fields["last_error"] = error
        else:
            fields["status"] = "active"
            fields["last_error"] = None
            row = self.get_connection(user_id) or {}
            interval = int(row.get("sync_interval_seconds") or 300)
            fields["next_sync_at"] = (now + timedelta(seconds=max(interval, 60))).isoformat()
        self.client.table("connections").update(fields).eq("user_id", user_id).execute()

    def active_user_ids(self) -> list[str]:
        result = self.client.table("connections").select("user_id").eq("status", "active").execute()
        return [row["user_id"] for row in (result.data or [])]

    def save_google_watch(
        self,
        user_id: str,
        *,
        channel_id: str,
        resource_id: str,
        expires_at: str,
    ) -> None:
        self.client.table("connections").update(
            {
                "google_watch_channel_id": channel_id,
                "google_watch_resource_id": resource_id,
                "google_watch_expires_at": expires_at,
            }
        ).eq("user_id", user_id).execute()

    def clear_google_watch(self, user_id: str) -> None:
        self.client.table("connections").update(
            {
                "google_watch_channel_id": None,
                "google_watch_resource_id": None,
                "google_watch_expires_at": None,
            }
        ).eq("user_id", user_id).execute()

    def find_user_by_google_channel(self, channel_id: str) -> str | None:
        result = (
            self.client.table("connections")
            .select("user_id")
            .eq("google_watch_channel_id", channel_id)
            .limit(1)
            .execute()
        )
        rows = result.data or []
        return str(rows[0]["user_id"]) if rows else None

    def users_needing_watch_renewal(self, within_seconds: int = 3600) -> list[dict[str, Any]]:
        """Users with no watch yet, or a watch expiring soon."""
        from datetime import datetime, timedelta, timezone

        cutoff = (datetime.now(timezone.utc) + timedelta(seconds=within_seconds)).isoformat()
        result = (
            self.client.table("connections")
            .select("user_id,google_watch_channel_id,google_watch_expires_at")
            .eq("status", "active")
            .or_(
                "google_watch_channel_id.is.null,"
                f"google_watch_expires_at.lte.{cutoff}"
            )
            .execute()
        )
        return result.data or []
