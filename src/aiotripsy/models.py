"""Data models for the Tripsy public API.

Models are deliberately tolerant: unknown fields are ignored, missing or ``null``
fields fall back to defaults, and naive timestamps are read as UTC. Tripsy does
not publish response schemas, so parsing must survive additive API changes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, fields
from datetime import UTC, date, datetime, tzinfo
from typing import Any, ClassVar, get_origin, get_type_hints
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from mashumaro import DataClassDictMixin
from mashumaro.config import BaseConfig


def _parse_datetime(value: str) -> datetime | None:
    if not value:  # Tripsy sometimes sends "" for an unset time.
        return None
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


# IANA zone names, such as "America/Argentina/Buenos_Aires" or "Etc/GMT+5".
# Checked before ZoneInfo, which can raise RecursionError on long crafted keys.
_ZONE_NAME = re.compile(r"[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+){0,3}")


def _strict_bool(value: object) -> bool:
    # mashumaro's default is bool(value), which reads "false" as True.
    if not isinstance(value, bool):
        raise ValueError(f"expected true or false, got {type(value).__name__}")
    return value


def _strict_int(value: object) -> int:
    # mashumaro's default is int(value), which turns True into 1 and 1.5 into 1.
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"expected an integer, got {type(value).__name__}")
    return value


def _parse_date(value: str) -> date | None:
    if not value:  # treat "" like the datetime fields do
        return None
    return date.fromisoformat(value)


def _zone(name: str | None) -> tzinfo:
    if not name or len(name) > 64 or not _ZONE_NAME.fullmatch(name):
        return UTC
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return UTC


def _localize(value: datetime | None, zone_name: str | None) -> datetime | None:
    if value is None:
        return None
    try:
        return value.astimezone(_zone(zone_name))
    except OverflowError:  # within hours of year 1 or 9999
        return value


_LIST_FIELDS: dict[type, tuple[str, ...]] = {}


def _list_fields(cls: type) -> tuple[str, ...]:
    """Names of a model's fields declared as ``list[...]``, worked out once per model."""
    if cls not in _LIST_FIELDS:
        hints = get_type_hints(cls)
        _LIST_FIELDS[cls] = tuple(f.name for f in fields(cls) if get_origin(hints[f.name]) is list)
    return _LIST_FIELDS[cls]


class _TripsyModel(DataClassDictMixin):
    """Base class with lenient parsing shared by all models."""

    # Fields holding a user. Tripsy sends some as an object and some as a bare ID.
    _user_fields: ClassVar[tuple[str, ...]] = ()
    # Fields holding a list of user IDs, which may come as objects with an ID.
    _user_id_lists: ClassVar[tuple[str, ...]] = ()

    class Config(BaseConfig):
        serialization_strategy = {  # noqa: RUF012
            datetime: {"deserialize": _parse_datetime},
            date: {"deserialize": _parse_date},
            bool: {"deserialize": _strict_bool},
            int: {"deserialize": _strict_int},
        }

    @classmethod
    def __pre_deserialize__(cls, d: dict[Any, Any]) -> dict[Any, Any]:
        # Treat explicit nulls like missing keys so field defaults apply.
        cleaned = {key: value for key, value in d.items() if value is not None}
        for name in _list_fields(cls):
            # mashumaro would iterate a string or dict into a list of characters or keys.
            if name in cleaned and not isinstance(cleaned[name], list):
                kind = type(cleaned[name]).__name__
                raise ValueError(f'Field "{name}" of {cls.__name__} must be a list, not {kind}')
        for name in cls._user_fields:
            if isinstance(cleaned.get(name), int):  # True becomes {"id": True}, then fails
                cleaned[name] = {"id": cleaned[name]}
        for name in cls._user_id_lists:
            if name in cleaned:
                cleaned[name] = _ids(cleaned[name])
        return cleaned


def _ids(values: list[Any]) -> list[int]:
    """Return IDs from a list that may hold IDs or objects with an ``id``."""
    ids: list[int] = []
    for value in values:
        if isinstance(value, dict):
            value = value.get("id")
        if isinstance(value, int) and not isinstance(value, bool):
            ids.append(value)
    return ids


@dataclass(frozen=True, kw_only=True)
class UserSummary(_TripsyModel):
    """A user as embedded in other objects, such as an item's owner."""

    id: int
    name: str = ""
    email: str | None = None
    photo_url: str | None = None


@dataclass(frozen=True, kw_only=True)
class User(_TripsyModel):
    """The authenticated Tripsy account (``GET /v1/me``)."""

    id: int
    name: str = ""
    username: str = ""
    email: str | None = None
    timezone: str | None = None
    language: str | None = None
    photo_url: str | None = None
    is_premium: bool = False
    premium_expiration_date: datetime | None = None
    is_tripit_connected: bool = False
    last_activity_date: datetime | None = None
    business: list[Any] = field(default_factory=list)
    default_currency: str | None = None
    store_currency: str | None = None
    calendar_identifier: str | None = field(default=None, repr=False)  # private feed ID
    calendar_emojis: bool = False
    calendar_hidden_categories: Any = None
    calendar_lodgings_all_day: bool = False
    calendar_trips_all_day: bool = False
    is_newsletter_subscriber: bool = False
    anonymous_email_identifier: str | None = field(default=None, repr=False)
    notifications_flights_general_enabled: bool = False
    notifications_flights_departure_and_arrival: bool = False
    notifications_collaborators_new_activities_enabled: bool = False


@dataclass(frozen=True, kw_only=True)
class AuthUser(_TripsyModel):
    """The alternative user-details view (``GET /auth/user/``)."""

    pk: int
    username: str = ""
    email: str = ""
    first_name: str = ""
    last_name: str = ""


@dataclass(frozen=True, kw_only=True)
class Trip(_TripsyModel):
    """A trip (``GET /v2/trips``)."""

    _user_fields = ("owner",)

    id: int
    internal_identifier: str | None = None
    name: str = ""
    description: str = ""
    timezone: str | None = None
    hidden: bool = False
    has_dates: bool = True
    starts_at: date | None = None
    ends_at: date | None = None
    number_of_days: int | None = None
    owner: UserSummary | None = None
    collaborators_count: int | None = None
    cover_gradient: int | None = None
    cover_image_url: str | None = None
    guests: list[Any] = field(default_factory=list)

    @classmethod
    def __pre_deserialize__(cls, d: dict[Any, Any]) -> dict[Any, Any]:
        """Read the member count from either field Tripsy uses."""
        # v2 sends the member count as "collaborators"; v1 also sends "collaborators_count".
        cleaned = super().__pre_deserialize__(d)
        if "collaborators_count" not in cleaned and isinstance(cleaned.get("collaborators"), int):
            cleaned["collaborators_count"] = cleaned["collaborators"]
        return cleaned

    def is_travelling(self, user_id: int) -> bool | None:
        """Return whether a guest, the owner included, is travelling on the trip.

        ``None`` if the user isn't among the guests or Tripsy doesn't say.
        ``guests`` is read leniently, so one odd entry can't break the trip.
        """
        for guest in self.guests:
            if not isinstance(guest, dict):
                continue
            guest_id = guest.get("id")
            if isinstance(guest_id, bool) or guest_id != user_id:
                continue
            permissions = guest.get("permissions")
            travelling = permissions.get("is_travelling") if isinstance(permissions, dict) else None
            return travelling if isinstance(travelling, bool) else None
        return None

    @property
    def dates(self) -> tuple[date, date] | None:
        """Return the trip's first and last day, or ``None`` if it is undated."""
        if not self.has_dates or self.starts_at is None or self.ends_at is None:
            return None
        return (self.starts_at, self.ends_at)


@dataclass(frozen=True, kw_only=True)
class Transportation(_TripsyModel):
    """A flight, train, car or other leg (``GET /v2/trip/{id}/transportations``)."""

    _user_fields = ("owner",)
    _user_id_lists = ("assigned_users",)

    id: int
    trip: int | None = None
    owner: UserSummary | None = None
    # The trip's guests it is for, as set in the app; usually empty.
    assigned_users: list[int] = field(default_factory=list)
    internal_identifier: str | None = None
    hidden: bool = False
    name: str = ""
    description: str = ""
    notes: str = ""
    phone: str | None = None
    website: str | None = None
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
    arrival_bags: str | None = None
    departure_apple_maps_id: str | None = None
    arrival_apple_maps_id: str | None = None
    coach_number: str | None = None
    vehicle_description: str | None = None
    flight_aware_identifier: str | None = None
    automatic_updates: bool = False
    distance_meters: float | None = None
    provider_url: str | None = field(default=None, repr=False)  # may be a manage-booking link
    provider_reservation_code: str | None = field(default=None, repr=False)  # PNR
    provider_reservation_description: str | None = None
    price: float | None = None
    currency: str | None = None
    created_at: datetime | None = None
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

    _user_fields = ("owner",)
    _user_id_lists = ("assigned_users",)

    id: int
    trip: int | None = None
    owner: UserSummary | None = None
    # The trip's guests it is for, as set in the app; usually empty.
    assigned_users: list[int] = field(default_factory=list)
    internal_identifier: str | None = None
    hidden: bool = False
    name: str = ""
    description: str = ""
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    timezone: str | None = None
    address: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    apple_maps_id: str | None = None
    google_places_id: str | None = None
    room_type: str | None = None
    room_number: str | None = None
    phone: str | None = None
    website: str | None = None
    notes: str = ""
    provider_location_url: str | None = None
    provider_reservation_code: str | None = field(default=None, repr=False)  # PNR
    provider_reservation_description: str | None = None
    price: float | None = None
    currency: str | None = None
    created_at: datetime | None = None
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

    _user_fields = ("owner",)
    _user_id_lists = ("assigned_users",)

    id: int
    trip: int | None = None
    owner: UserSummary | None = None
    # The trip's guests it is for, as set in the app; usually empty.
    assigned_users: list[int] = field(default_factory=list)
    internal_identifier: str | None = None
    hidden: bool = False
    name: str = ""
    description: str = ""
    notes: str = ""
    activity_type: str | None = None
    period: str | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    all_day: bool = False
    checked: bool = False
    timezone: str | None = None
    address: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    apple_maps_id: str | None = None
    google_places_id: str | None = None
    phone: str | None = None
    website: str | None = None
    provider_location_url: str | None = None
    provider_reservation_code: str | None = field(default=None, repr=False)  # PNR
    provider_reservation_description: str | None = None
    price: float | None = None
    currency: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @property
    def starts_local(self) -> datetime | None:
        """Start time in the activity's timezone."""
        return _localize(self.starts_at, self.timezone)

    @property
    def ends_local(self) -> datetime | None:
        """End time in the activity's timezone."""
        return _localize(self.ends_at, self.timezone)


@dataclass(frozen=True, kw_only=True)
class Expense(_TripsyModel):
    """A trip expense (``/v1/trip/{id}/expenses``)."""

    _user_fields = ("owner",)

    id: int
    trip: int | None = None
    owner: UserSummary | None = None
    title: str = ""
    date: datetime | None = None
    price: float | None = None
    currency: str | None = None


@dataclass(frozen=True, kw_only=True)
class CollaboratorPermissions(_TripsyModel):
    """What a trip member may do. Missing permissions read as not granted."""

    is_owner: bool = False
    can_edit: bool = False
    can_add_guests: bool = False
    can_see_expenses: bool = False
    can_edit_expenses: bool = False
    can_see_documents: bool = False
    can_edit_documents: bool = False
    is_travelling: bool = False
    receive_notifications: bool = False


@dataclass(frozen=True, kw_only=True)
class Collaborator(_TripsyModel):
    """A trip member or pending invitee (``joined`` is False until they accept)."""

    id: int
    name: str = ""
    email: str | None = None
    photo_url: str | None = None
    permissions: CollaboratorPermissions = field(default_factory=CollaboratorPermissions)
    joined: bool = False


@dataclass(frozen=True, kw_only=True)
class Favorite(_TripsyModel):
    """A favourite travel companion, or a pending invitation to become one."""

    _user_fields = ("favorite_user", "inviter")

    id: int
    favorite_user: UserSummary | None = None
    inviter: UserSummary | None = None
    automatic_suggest_on_new_trips: bool = False
    pending: bool = False
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(frozen=True, kw_only=True)
class Category(_TripsyModel):
    """A custom activity category; use ``slug`` as an activity's ``activity_type``."""

    _user_fields = ("owner",)

    id: int
    owner: UserSummary | None = None
    slug: str = ""
    name: str = ""
    icon_name: str | None = None
    color: str | None = None


@dataclass(frozen=True, kw_only=True)
class AlternativeEmail(_TripsyModel):
    """An extra email address on the account, for forwarding bookings."""

    id: int
    email: str = ""
    verified: bool = False


@dataclass(frozen=True, kw_only=True)
class EmailAttachment(_TripsyModel):
    """A file attached to an inbound email. Treat its contents as untrusted."""

    id: int
    filename: str = ""
    payload: str | None = field(default=None, repr=False)  # file contents, e.g. a boarding pass
    binary: bool = False
    mail_content_type: str | None = None
    content_id: str | None = None
    content_disposition: str | None = None
    charset: str | None = None
    content_transfer_encoding: str | None = None


@dataclass(frozen=True, kw_only=True)
class _Placement:
    """Which itinerary items an email or document is attached to."""

    activities: list[Any] = field(default_factory=list)
    hostings: list[Any] = field(default_factory=list)
    transportations: list[Any] = field(default_factory=list)

    @property
    def activity_ids(self) -> list[int]:
        """IDs of the activities it is attached to."""
        return _ids(self.activities)

    @property
    def hosting_ids(self) -> list[int]:
        """IDs of the stays it is attached to."""
        return _ids(self.hostings)

    @property
    def transportation_ids(self) -> list[int]:
        """IDs of the legs it is attached to."""
        return _ids(self.transportations)


@dataclass(frozen=True, kw_only=True)
class AutomationEmail(_TripsyModel):
    """An inbound email waiting for manual review (``/v1/automation/emails``).

    Lists fill ``attachments_count``; the detail view adds ``content`` and
    ``attachments``. Treat the content as untrusted.
    """

    id: int
    unique_parser_identifier: str | None = None
    date: datetime | None = None
    subject: str = ""
    body_preview: str = field(default="", repr=False)
    content: str | None = field(default=None, repr=False)
    attachments_count: int | None = None
    attachments: list[EmailAttachment] = field(default_factory=list)


@dataclass(frozen=True, kw_only=True)
class BookingEmail(_Placement, _TripsyModel):
    """An original booking email attached to a trip or item. Treat it as untrusted.

    Trip-level lists say where each email sits through the placement lists; an
    email in none of them is attached to the trip itself.
    """

    id: int
    unique_parser_identifier: str | None = None
    date: datetime | None = None
    subject: str = ""
    body_preview: str = field(default="", repr=False)
    content: str | None = field(default=None, repr=False)
    attachments: list[EmailAttachment] = field(default_factory=list)


@dataclass(frozen=True, kw_only=True)
class Document(_Placement, _TripsyModel):
    """A file or link attached to a trip or item.

    ``url`` is a storage reference for files; use
    :meth:`TripsyClient.async_get_document_download` to open one.
    """

    _user_fields = ("owner",)

    id: int
    title: str = ""
    description: str | None = None
    owner: UserSummary | None = None
    file_type: str | None = None
    url: str | None = field(default=None, repr=False)  # link documents may be share links
    thumb_url: str | None = None
    favicon_url: str | None = None
    temp_read_url: str | None = field(default=None, repr=False)  # signed URL
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(frozen=True, kw_only=True)
class DocumentDownload(_TripsyModel):
    """A short-lived download link. Treat the URL as a secret until it expires."""

    download_url: str = field(repr=False)  # signed URL
    file_type: str | None = None
    title: str = ""
    expires_at: datetime | None = None


@dataclass(frozen=True, kw_only=True)
class UploadTicket(_TripsyModel):
    """Where and how to upload file bytes (``POST /v1/storage/uploads``).

    Send the bytes with ``method`` to ``upload_url`` using exactly ``headers``,
    and never with Tripsy credentials. Public images come back with
    ``public_url``; private documents with ``upload_token`` for attaching.
    """

    upload_url: str = field(repr=False)  # presigned URL
    method: str = "PUT"
    headers: dict[str, str] = field(default_factory=dict, repr=False)  # may carry a receipt
    object_key: str = ""
    bucket: str | None = None
    purpose: str = ""
    visibility: str | None = None
    content_length: int | None = None
    expires_at: datetime | None = None
    upload_token: str | None = field(default=None, repr=False)
    public_url: str | None = None
