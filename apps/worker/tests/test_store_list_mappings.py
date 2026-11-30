"""list_mappings must page past PostgREST's default 1000-row cap."""

from __future__ import annotations

from calbridge.store import Store


class _FakeQuery:
    def __init__(self, rows: list[dict]):
        self._rows = rows
        self._start = 0
        self._end = len(rows) - 1

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, *_args, **_kwargs):
        return self

    def range(self, start: int, end: int):
        self._start = start
        self._end = end
        return self

    def execute(self):
        return type("Result", (), {"data": self._rows[self._start : self._end + 1]})()


class _FakeClient:
    def __init__(self, rows: list[dict]):
        self._rows = rows
        self.range_calls: list[tuple[int, int]] = []

    def table(self, _name: str):
        parent = self

        class _TrackingQuery(_FakeQuery):
            def range(self, start: int, end: int):
                parent.range_calls.append((start, end))
                return super().range(start, end)

        return _TrackingQuery(self._rows)


def _row(i: int) -> dict:
    return {
        "apple_uid": f"uid-{i}",
        "apple_calendar_href": "https://caldav.example/personal/",
        "google_event_id": f"g-{i}",
        "apple_etag": f'"a-{i}"',
        "google_etag": f'"g-{i}"',
        "origin": "apple",
        "generation": 1,
        "last_written_hash": "h",
    }


def test_list_mappings_pages_beyond_1000_rows():
    rows = [_row(i) for i in range(2503)]
    client = _FakeClient(rows)
    store = Store.__new__(Store)
    store.client = client
    store.encryption_key = "unused"

    mappings = store.list_mappings("user-1")

    assert len(mappings) == 2503
    assert mappings[0].apple_uid == "uid-0"
    assert mappings[-1].apple_uid == "uid-2502"
    assert client.range_calls == [(0, 999), (1000, 1999), (2000, 2999)]
