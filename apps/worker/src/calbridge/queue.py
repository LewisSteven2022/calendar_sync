"""Supabase-backed sync job queue helpers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4


@dataclass(frozen=True)
class SyncJob:
    id: str
    user_id: str
    reason: str
    status: str
    attempts: int
    max_attempts: int
    priority: int
    available_at: str | None = None
    claimed_by: str | None = None
    last_error: str | None = None


def _row_to_job(row: dict[str, Any]) -> SyncJob:
    return SyncJob(
        id=str(row["id"]),
        user_id=str(row["user_id"]),
        reason=str(row.get("reason") or "schedule"),
        status=str(row.get("status") or "pending"),
        attempts=int(row.get("attempts") or 0),
        max_attempts=int(row.get("max_attempts") or 5),
        priority=int(row.get("priority") or 100),
        available_at=row.get("available_at"),
        claimed_by=row.get("claimed_by"),
        last_error=row.get("last_error"),
    )


class JobQueue:
    def __init__(self, client: Any, worker_id: str | None = None):
        self.client = client
        self.worker_id = worker_id or f"worker-{uuid4().hex[:10]}"

    def enqueue(
        self,
        user_id: str,
        *,
        reason: str = "schedule",
        priority: int = 100,
        available_at: datetime | None = None,
    ) -> str:
        params: dict[str, Any] = {
            "p_user_id": user_id,
            "p_reason": reason,
            "p_priority": priority,
        }
        if available_at is not None:
            params["p_available_at"] = available_at.astimezone(timezone.utc).isoformat()
        result = self.client.rpc("enqueue_sync_job", params).execute()
        return str(result.data)

    def claim(self, limit: int) -> list[SyncJob]:
        result = self.client.rpc(
            "claim_sync_jobs",
            {"p_limit": int(limit), "p_worker_id": self.worker_id},
        ).execute()
        rows = result.data or []
        if isinstance(rows, dict):
            rows = [rows]
        return [_row_to_job(row) for row in rows]

    def complete(
        self,
        job_id: str,
        *,
        ok: bool,
        error: str | None = None,
        result: dict[str, Any] | None = None,
        retry_delay_seconds: int = 60,
    ) -> None:
        self.client.rpc(
            "complete_sync_job",
            {
                "p_job_id": job_id,
                "p_ok": ok,
                "p_error": error,
                "p_result": result,
                "p_retry_delay_seconds": retry_delay_seconds,
            },
        ).execute()

    def requeue_stale(self, stale_after_seconds: int = 900) -> int:
        result = self.client.rpc(
            "requeue_stale_sync_jobs",
            {"p_stale_after_seconds": int(stale_after_seconds)},
        ).execute()
        try:
            return int(result.data or 0)
        except (TypeError, ValueError):
            return 0

    def enqueue_due_users(self, limit: int = 100) -> int:
        """Enqueue active users whose next_sync_at is due (or null)."""
        now = datetime.now(timezone.utc).isoformat()
        due = (
            self.client.table("connections")
            .select("user_id,next_sync_at")
            .eq("status", "active")
            .or_(f"next_sync_at.is.null,next_sync_at.lte.{now}")
            .limit(limit)
            .execute()
        )
        count = 0
        for row in due.data or []:
            self.enqueue(str(row["user_id"]), reason="schedule", priority=100)
            count += 1
        return count
