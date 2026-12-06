from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal

Origin = Literal["apple", "google"]
ActionType = Literal[
    "create_google",
    "update_google",
    "delete_google",
    "create_apple",
    "update_apple",
    "delete_apple",
]


@dataclass(frozen=True)
class NormalizedEvent:
    uid: str
    calendar_href: str
    summary: str
    description: str
    location: str
    start: datetime | date
    end: datetime | date
    all_day: bool
    rrule: str | None
    etag: str | None
    updated: datetime | None
    origin: Origin
    google_event_id: str | None = None
    writable: bool = True
    # Google Calendar eventType (default/birthday/focusTime/...). None for Apple-origin events.
    google_event_type: str | None = None
    # Apple EXDATE values for skipped occurrences of a recurring series.
    exdates: tuple[datetime | date, ...] = ()


@dataclass
class EventMapping:
    apple_uid: str
    apple_calendar_href: str
    google_event_id: str
    apple_etag: str | None
    google_etag: str | None
    origin: Origin
    generation: int
    last_written_hash: str | None = None


@dataclass(frozen=True)
class SyncAction:
    type: ActionType
    event: NormalizedEvent | None
    mapping: EventMapping | None
    reason: str
    extra: dict[str, str] = field(default_factory=dict)
