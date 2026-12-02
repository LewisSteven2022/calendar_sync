"""Concurrent syncs for the same user must not both run create paths."""

from __future__ import annotations

import threading
import time
from unittest.mock import MagicMock

from calbridge.apply import run_user_sync


def test_second_sync_skips_while_first_holds_lock(monkeypatch):
    store = MagicMock()
    store.icloud_password.return_value = ("apple@example.com", "pw")
    store.google_refresh_token.return_value = "refresh"
    store.list_calendars.return_value = [
        {"href": "https://cal/a/", "enabled": True, "writable": True, "is_default": True}
    ]
    store.list_mappings.return_value = []

    started = threading.Event()
    release = threading.Event()

    def slow_list_events(*_args, **_kwargs):
        started.set()
        release.wait(timeout=2)
        return []

    monkeypatch.setattr("calbridge.apply.icloud.list_events", slow_list_events)
    monkeypatch.setattr("calbridge.apply.google_cal.list_primary_events", lambda *_a, **_k: [])
    monkeypatch.setattr(
        "calbridge.engine.reconcile",
        lambda *_a, **_k: [],
    )
    monkeypatch.setattr("calbridge.apply.apply_actions", lambda *_a, **_k: {})

    results: list[dict] = []

    def first():
        results.append(run_user_sync(store, "user-1", "cid", "sec"))

    def second():
        started.wait(timeout=2)
        results.append(run_user_sync(store, "user-1", "cid", "sec"))
        release.set()

    t1 = threading.Thread(target=first)
    t2 = threading.Thread(target=second)
    t1.start()
    t2.start()
    t1.join(timeout=3)
    t2.join(timeout=3)

    assert any(r.get("status") == "skipped" for r in results)
    assert any("synced_at" in r for r in results)
