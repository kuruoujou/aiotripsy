"""Writable fields for create and update calls, from Tripsy's API documentation.

Every key is optional; send only what you want to set. ``date`` and ``datetime``
values are converted for you. Naive datetimes are treated as UTC.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import TypedDict


class InvitePermissions(TypedDict, total=False):
    """Permissions offered when inviting a guest. Tripsy caps them at your own."""

    title: str
    read_only: bool
    can_add_guests: bool
    can_see_expenses: bool
    can_edit_expenses: bool
    can_see_documents: bool
    can_edit_documents: bool
    is_travelling: bool


class GuestInvite(TypedDict):
    """A known user to invite while creating a trip."""

    user_id: int
    permissions: InvitePermissions


class TripFields(TypedDict, total=False):
    """``POST /v1/trips`` and ``PATCH /v1/trips/{id}``."""

    internal_identifier: str
    name: str
    timezone: str
    hidden: bool
    description: str
    starts_at: date
    ends_at: date
    cover_gradient: int
    cover_image_url: str
    has_dates: bool
    number_of_days: int
    guest_invites: list[GuestInvite]  # create only


class TransportationFields(TypedDict, total=False):
    """``POST /v1/trip/{id}/transportations`` and its detail ``PATCH``."""

    internal_identifier: str
    hidden: bool
    name: str
    description: str
    notes: str
    transportation_type: str
    phone: str
    website: str
    departure_description: str
    departure_at: datetime
    departure_timezone: str
    departure_address: str
    departure_longitude: float
    departure_latitude: float
    departure_apple_maps_id: str
    arrival_description: str
    arrival_at: datetime
    arrival_timezone: str
    arrival_address: str
    arrival_longitude: float
    arrival_latitude: float
    arrival_apple_maps_id: str
    company: str
    seat_number: str
    seat_class: str
    transport_number: str
    actual_transport_number: str
    coach_number: str
    vehicle_description: str
    departure_terminal: str
    departure_gate: str
    arrival_terminal: str
    arrival_gate: str
    arrival_bags: str
    flight_aware_identifier: str
    automatic_updates: bool
    provider_url: str
    provider_reservation_code: str
    provider_reservation_description: str
    distance_meters: float
    price: float
    currency: str


class HostingFields(TypedDict, total=False):
    """``POST /v1/trip/{id}/hostings`` and its detail ``PATCH``."""

    internal_identifier: str
    hidden: bool
    starts_at: datetime
    ends_at: datetime
    timezone: str
    name: str
    description: str
    address: str
    longitude: float
    latitude: float
    phone: str
    apple_maps_id: str
    room_type: str
    room_number: str
    website: str
    notes: str
    provider_location_url: str
    provider_reservation_code: str
    provider_reservation_description: str
    google_places_id: str
    price: float
    currency: str


class ActivityFields(TypedDict, total=False):
    """``POST /v1/trip/{id}/activities`` and its detail ``PATCH``.

    ``activity_type`` is a built-in type such as ``tour`` or a custom category slug.
    """

    internal_identifier: str
    hidden: bool
    activity_type: str
    period: str
    starts_at: datetime
    ends_at: datetime
    all_day: bool
    name: str
    description: str
    phone: str
    website: str
    checked: bool
    address: str
    longitude: float
    latitude: float
    notes: str
    apple_maps_id: str
    timezone: str
    provider_location_url: str
    provider_reservation_code: str
    provider_reservation_description: str
    google_places_id: str
    price: float
    currency: str


class ExpenseFields(TypedDict, total=False):
    """``POST /v1/trip/{id}/expenses`` and its detail ``PATCH``."""

    title: str
    date: datetime
    price: float
    currency: str


class CategoryFields(TypedDict, total=False):
    """``POST /v1/categories`` and ``PATCH /v1/categories/{id}``."""

    name: str
    slug: str
    icon_name: str
    color: str


class ProfileFields(TypedDict, total=False):
    """``PATCH /v1/me``."""

    photo_url: str
    username: str
    email: str
    name: str
    language: str
    calendar_emojis: bool
    calendar_hidden_categories: list[str]
    calendar_lodgings_all_day: bool
    calendar_trips_all_day: bool
    timezone: str
    default_currency: str
    store_currency: str
    notifications_flights_general_enabled: bool
    notifications_flights_departure_and_arrival: bool
    notifications_collaborators_new_activities_enabled: bool


class AuthUserFields(TypedDict, total=False):
    """``PATCH /auth/user/``."""

    username: str
    first_name: str
    last_name: str


class PermissionFields(TypedDict, total=False):
    """``PATCH /v1/trip/{id}/collaborator/{user_id}/permissions``."""

    can_edit: bool
    can_add_guests: bool
    can_see_expenses: bool
    can_edit_expenses: bool
    can_see_documents: bool
    can_edit_documents: bool
    is_travelling: bool
    receive_notifications: bool


class DocumentFields(TypedDict, total=False):
    """Attach a document. Links use an HTTP(S) ``url`` with ``file_type="url"``.

    For uploaded files use :meth:`TripsyClient.async_upload_document`, or pass the
    upload ticket's ``object_key`` as ``url`` along with its ``upload_token``.
    """

    url: str
    file_type: str
    title: str
    description: str
    thumb_url: str
    favicon_url: str
    upload_token: str


class DocumentMetadataFields(TypedDict, total=False):
    """``PATCH /v1/documents/{id}``. Empty strings clear a value."""

    title: str
    description: str
    thumb_url: str
    favicon_url: str
