"""active_user_ids must keep retrying connections stuck in status=error."""

from __future__ import annotations

from calbridge.store import Store


class _FakeQuery:
    def __init__(self, rows: list[dict]):
        self._rows = rows
        self._statuses: list[str] | None = None

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, key: str, value: str):
        if key == "status":
            self._statuses = [value]
        return self

    def in_(self, key: str, values: list[str]):
        if key == "status":
            self._statuses = list(values)
        return self

    def execute(self):
        rows = self._rows
        if self._statuses is not None:
            rows = [r for r in rows if r.get("status") in self._statuses]
        return type("Result", (), {"data": rows})()


class _FakeClient:
    def __init__(self, rows: list[dict]):
        self._rows = rows

    def table(self, _name: str):
        return _FakeQuery(self._rows)


def test_active_user_ids_includes_error_status():
    store = Store.__new__(Store)
    store.client = _FakeClient(
        [
            {"user_id": "u-active", "status": "active"},
            {"user_id": "u-error", "status": "error"},
            {"user_id": "u-onboarding", "status": "onboarding"},
        ]
    )
    store.encryption_key = "unused"

    assert store.active_user_ids() == ["u-active", "u-error"]
