from __future__ import annotations

import asyncio
import contextlib
import os
from contextlib import asynccontextmanager
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Header, HTTPException, Request
from pydantic import BaseModel

from calbridge.apply import run_user_sync
from calbridge.config import get_settings
from calbridge.icloud import ICloudError, discover_calendars
from calbridge.queue import JobQueue
from calbridge.runtime import queue_tick
from calbridge.store import Store

settings = get_settings()
_loop_started = False
_worker_id = settings.worker_id or f"fly-{os.getenv('FLY_MACHINE_ID') or uuid4().hex[:10]}"


def _store() -> Store:
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=500, detail="Supabase is not configured on the worker")
    if not settings.app_encryption_key:
        raise HTTPException(status_code=500, detail="APP_ENCRYPTION_KEY is missing")
    return Store(settings.supabase_url, settings.supabase_service_role_key, settings.app_encryption_key)


def _queue(store: Store | None = None) -> JobQueue:
    store = store or _store()
    return JobQueue(store.client, worker_id=_worker_id)


def _auth(secret: str | None) -> None:
    if secret != settings.worker_secret:
        raise HTTPException(status_code=401, detail="Invalid worker secret")


class DiscoverBody(BaseModel):
    user_id: str
    apple_id: str
    app_password: str


class SaveCalendarsBody(BaseModel):
    user_id: str
    calendars: list[dict[str, Any]]
    default_href: str


class GoogleBody(BaseModel):
    user_id: str
    refresh_token: str
    email: str


class SyncBody(BaseModel):
    user_id: str


class EnqueueBody(BaseModel):
    user_id: str
    reason: str = "manual"
    priority: int = 50


async def _loop() -> None:
    """Queue scheduler/claimer loop (replaces sync-all-users poll)."""
    poll = max(5, int(settings.queue_poll_seconds or 15))
    concurrency = max(1, int(settings.sync_concurrency or 4))
    while True:
        try:
            store = _store()
            queue = _queue(store)
            stats = await queue_tick(
                store,
                queue,
                google_client_id=settings.google_client_id,
                google_client_secret=settings.google_client_secret,
                concurrency=concurrency,
                webhook_url=settings.worker_public_url or "",
            )
            if stats.get("claimed") or stats.get("due_enqueued") or stats.get("watches_renewed"):
                print(f"worker: queue tick {stats}")
        except Exception as exc:
            print(f"worker: queue tick failed: {exc}")
        await asyncio.sleep(poll)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global _loop_started
    task = asyncio.create_task(_loop())
    _loop_started = True
    try:
        yield
    finally:
        _loop_started = False
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="Daybridge worker", lifespan=lifespan)


@app.get("/health")
def health() -> dict[str, str]:
    return {"ok": "true", "worker_id": _worker_id, "mode": "queue"}


@app.post("/google")
def save_google(body: GoogleBody, x_worker_secret: str | None = Header(default=None)) -> dict[str, str]:
    _auth(x_worker_secret)
    _store().set_google(body.user_id, body.refresh_token, body.email)
    return {"status": "ok"}


@app.post("/icloud/discover")
def icloud_discover(body: DiscoverBody, x_worker_secret: str | None = Header(default=None)) -> dict:
    _auth(x_worker_secret)
    try:
        calendars = discover_calendars(body.apple_id, body.app_password)
    except ICloudError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    _store().set_icloud(body.user_id, body.apple_id, body.app_password)
    return {"calendars": calendars}


@app.post("/icloud/calendars")
def save_calendars(body: SaveCalendarsBody, x_worker_secret: str | None = Header(default=None)) -> dict[str, str]:
    _auth(x_worker_secret)
    store = _store()
    store.replace_calendars(body.user_id, body.calendars, body.default_href)
    job_id = _queue(store).enqueue(body.user_id, reason="onboarding", priority=10)
    return {"status": "active", "job_id": job_id}


@app.post("/enqueue")
def enqueue_sync(body: EnqueueBody, x_worker_secret: str | None = Header(default=None)) -> dict[str, str]:
    """Enqueue a per-user sync job (preferred web/dashboard path)."""
    _auth(x_worker_secret)
    reason = body.reason if body.reason in {"schedule", "manual", "google_push", "onboarding", "retry"} else "manual"
    job_id = _queue().enqueue(body.user_id, reason=reason, priority=body.priority)
    return {"status": "queued", "job_id": job_id}


@app.post("/sync")
async def sync_one(body: SyncBody, x_worker_secret: str | None = Header(default=None)) -> dict:
    """Legacy immediate sync. Prefer /enqueue for production paths."""
    _auth(x_worker_secret)
    try:
        return await asyncio.to_thread(
            run_user_sync,
            _store(),
            body.user_id,
            settings.google_client_id,
            settings.google_client_secret,
        )
    except Exception as exc:
        _store().mark_sync(body.user_id, error=str(exc))
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/google/push")
async def google_push(request: Request) -> dict[str, str]:
    """Google Calendar push notification webhook (no worker secret; channel id authenticates)."""
    channel_id = request.headers.get("X-Goog-Channel-ID") or ""
    resource_state = (request.headers.get("X-Goog-Resource-State") or "").lower()
    if not channel_id:
        raise HTTPException(status_code=400, detail="Missing X-Goog-Channel-ID")
    if resource_state == "sync":
        # Initial verification handshake from Google.
        return {"status": "ok"}
    store = _store()
    user_id = store.find_user_by_google_channel(channel_id)
    if not user_id:
        # Unknown/expired channel — acknowledge to stop retries.
        return {"status": "ignored"}
    # Debounce: ignore pushes that fire right after our own writes.
    row = store.get_connection(user_id) or {}
    if row.get("status") == "paused":
        return {"status": "paused"}
    last_sync = row.get("last_sync_at")
    if last_sync:
        from datetime import datetime, timezone

        try:
            ts = datetime.fromisoformat(str(last_sync).replace("Z", "+00:00"))
            age = (datetime.now(timezone.utc) - ts).total_seconds()
            if age < 90:
                return {"status": "debounced"}
        except ValueError:
            pass
    job_id = _queue(store).enqueue(user_id, reason="google_push", priority=20)
    return {"status": "queued", "job_id": job_id}


@app.post("/run-loop")
async def run_loop(x_worker_secret: str | None = Header(default=None)) -> dict[str, str]:
    """Optional manual kick; no-op if the lifespan loop is already running."""
    global _loop_started
    _auth(x_worker_secret)
    if _loop_started:
        return {"status": "already_running"}
    asyncio.create_task(_loop())
    _loop_started = True
    return {"status": "started"}
