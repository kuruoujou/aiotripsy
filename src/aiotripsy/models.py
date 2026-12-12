"""Data models for the Tripsy public API.

Models are deliberately tolerant: unknown fields are ignored, missing or ``null``
fields fall back to defaults, and naive timestamps are read as UTC. Tripsy does
not publish response schemas, so parsing must survive additive API changes.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, tzinfo
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from mashumaro import DataClassDictMixin
from mashumaro.config import BaseConfig


def _parse_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _zone(name: str | None) -> tzinfo:
    if not name:
        return UTC
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return UTC


def _localize(value: datetime | None, zone_name: str | None) -> datetime | None:
    if value is None:
        return None
    return value.astimezone(_zone(zone_name))


class _TripsyModel(DataClassDictMixin):
    """Base class with lenient parsing shared by all models."""

    class Config(BaseConfig):
        serialization_strategy = {  # noqa: RUF012
            datetime: {"deserialize": _parse_datetime},
        }

    @classmethod
    def __pre_deserialize__(cls, d: dict[Any, Any]) -> dict[Any, Any]:
        # Treat explicit nulls like missing keys so field defaults apply.
        return {key: value for key, value in d.items() if value is not None}


@dataclass(frozen=True, kw_only=True)
class User(_TripsyModel):
    """The authenticated Tripsy account (``GET /v1/me``)."""

    id: int
    name: str = ""
    username: str = ""
    email: str | None = None
    timezone: str | None = None


@dataclass(frozen=True, kw_only=True)
class Trip(_TripsyModel):
    """A trip (``GET /v2/trips``)."""

    id: int
    name: str = ""
    description: str = ""
    timezone: str | None = None
    hidden: bool = False
    has_dates: bool = True
    starts_at: date | None = None
    ends_at: date | None = None
    number_of_days: int | None = None
    owner: int | None = None
    cover_image_url: str | None = None

    @property
    def dates(self) -> tuple[date, date] | None:
        """Return the trip's first and last day, or ``None`` if it is undated."""
        if not self.has_dates or self.starts_at is None or self.ends_at is None:
            return None
        return (self.starts_at, self.ends_at)


@dataclass(frozen=True, kw_only=True)
class Transportation(_TripsyModel):
    """A flight, train, car or other leg (``GET /v2/trip/{id}/transportations``)."""

    id: int
    trip: int | None = None
    hidden: bool = False
    name: str = ""
    transportation_type: str | None = None
    company: str | None = None
    transport_number: str | None = None
    actual_transport_number: str | None = None
    seat_number: str | None = None
    seat_class: str | None = None
    departure_description: str | None = None
    departure_address: str | None = None
    departure_at: datetime | None = None
    departure_timezone: str | None = None
    departure_latitude: float | None = None
    departure_longitude: float | None = None
    departure_terminal: str | None = None
    departure_gate: str | None = None
    arrival_description: str | None = None
    arrival_address: str | None = None
    arrival_at: datetime | None = None
    arrival_timezone: str | None = None
    arrival_latitude: float | None = None
    arrival_longitude: float | None = None
    arrival_terminal: str | None = None
    arrival_gate: str | None = None
    provider_reservation_code: str | None = None
    updated_at: datetime | None = None

    @property
    def is_flight(self) -> bool:
        """Return True if this leg is a flight."""
        return self.transportation_type == "airplane"

    @property
    def departure_local(self) -> datetime | None:
        """Departure time in the departure location's timezone."""
        return _localize(self.departure_at, self.departure_timezone)

    @property
    def arrival_local(self) -> datetime | None:
        """Arrival time in the arrival location's timezone."""
        return _localize(self.arrival_at, self.arrival_timezone)


@dataclass(frozen=True, kw_only=True)
class Hosting(_TripsyModel):
    """A stay such as a hotel or rental (``GET /v2/trip/{id}/hostings``)."""

    id: int
    trip: int | None = None
    hidden: bool = False
    name: str = ""
    description: str = ""
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    timezone: str | None = None
    address: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    room_type: str | None = None
    room_number: str | None = None
    phone: str | None = None
    website: str | None = None
    provider_reservation_code: str | None = None
    updated_at: datetime | None = None

    @property
    def starts_local(self) -> datetime | None:
        """Check-in time in the stay's timezone."""
        return _localize(self.starts_at, self.timezone)

    @property
    def ends_local(self) -> datetime | None:
        """Check-out time in the stay's timezone."""
        return _localize(self.ends_at, self.timezone)


@dataclass(frozen=True, kw_only=True)
class Activity(_TripsyModel):
    """A planned activity (``GET /v2/trip/{id}/activities``)."""

    id: int
    trip: int | None = None
    hidden: bool = False
    name: str = ""
    description: str = ""
    activity_type: str | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    all_day: bool = False
    checked: bool = False
    timezone: str | None = None
    address: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    provider_reservation_code: str | None = None
    updated_at: datetime | None = None

    @property
    def starts_local(self) -> datetime | None:
        """Start time in the activity's timezone."""
        return _localize(self.starts_at, self.timezone)

    @property
    def ends_local(self) -> datetime | None:
        """End time in the activity's timezone."""
        return _localize(self.ends_at, self.timezone)
