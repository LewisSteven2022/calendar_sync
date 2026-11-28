from __future__ import annotations

import asyncio
from typing import Any

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

from calbridge.apply import run_user_sync
from calbridge.config import get_settings
from calbridge.icloud import ICloudError, discover_calendars
from calbridge.store import Store

app = FastAPI(title="Daybridge worker")
settings = get_settings()


def _store() -> Store:
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=500, detail="Supabase is not configured on the worker")
    if not settings.app_encryption_key:
        raise HTTPException(status_code=500, detail="APP_ENCRYPTION_KEY is missing")
    return Store(settings.supabase_url, settings.supabase_service_role_key, settings.app_encryption_key)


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


@app.get("/health")
def health() -> dict[str, str]:
    return {"ok": "true"}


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
    _store().replace_calendars(body.user_id, body.calendars, body.default_href)
    return {"status": "active"}


@app.post("/sync")
def sync_one(body: SyncBody, x_worker_secret: str | None = Header(default=None)) -> dict:
    _auth(x_worker_secret)
    try:
        return run_user_sync(_store(), body.user_id, settings.google_client_id, settings.google_client_secret)
    except Exception as exc:
        _store().mark_sync(body.user_id, error=str(exc))
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/run-loop")
async def run_loop(x_worker_secret: str | None = Header(default=None)) -> dict[str, str]:
    _auth(x_worker_secret)
    asyncio.create_task(_loop())
    return {"status": "started"}


async def _loop() -> None:
    store = _store()
    while True:
        for user_id in store.active_user_ids():
            try:
                run_user_sync(store, user_id, settings.google_client_id, settings.google_client_secret)
            except Exception as exc:
                store.mark_sync(user_id, error=str(exc))
        await asyncio.sleep(60)
