"""Per-user lock skips overlapping run_user_sync."""

from unittest.mock import MagicMock, patch

from calbridge.apply import _lock_for, run_user_sync


def test_overlapping_sync_is_skipped():
    store = MagicMock()
    lock = _lock_for("user-lock-1")
    assert lock.acquire(blocking=False)
    try:
        with (
            patch("calbridge.apply.icloud.list_events", return_value=[]),
            patch("calbridge.apply.google_cal.list_primary_events", return_value=[]),
            patch("calbridge.apply.apply_actions", return_value={}),
        ):
            result = run_user_sync(store, "user-lock-1", "cid", "csec")
        assert result.get("skipped") is True
        assert result.get("status") == "skipped"
    finally:
        lock.release()
