from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from aiotripsy.models import (
    Activity,
    BookingEmail,
    Collaborator,
    CollaboratorPermissions,
    Document,
    Favorite,
    Hosting,
    Transportation,
    Trip,
    User,
    UserSummary,
)

from . import payloads
from .conftest import load_fixture


def test_user_parses_identity_fields() -> None:
    user = User.from_dict(load_fixture("me.json"))

    assert user.id == 1
    assert user.name == "Test User"
    assert user.email == "test@example.com"
    assert user.timezone == "America/Sao_Paulo"


def test_trip_parses_dates_and_timezone() -> None:
    trip = Trip.from_dict(load_fixture("trips_page1.json")["results"][0])

    assert trip.id == 42
    assert trip.name == "Italy"
    assert trip.timezone == "Europe/Rome"
    assert trip.dates == (date(2026, 6, 1), date(2026, 6, 15))


def test_trip_without_dates_ignores_stored_dates() -> None:
    # The API docs say has_dates=false is authoritative over starts_at/ends_at.
    trip = Trip.from_dict(load_fixture("trips_page2.json")["results"][0])

    assert trip.has_dates is False
    assert trip.dates is None


def test_unknown_fields_are_ignored() -> None:
    trip = Trip.from_dict(load_fixture("trips_page2.json")["results"][0])

    assert trip.id == 43


def test_minimal_payload_parses_with_defaults() -> None:
    trip = Trip.from_dict({"id": 5})

    assert trip.name == ""
    assert trip.timezone is None
    assert trip.dates is None


def test_transportation_times_are_utc_aware() -> None:
    leg = Transportation.from_dict(load_fixture("transportations.json")["results"][0])

    assert leg.departure_at == datetime(2026, 5, 31, 22, 30, tzinfo=UTC)
    assert leg.arrival_at == datetime(2026, 6, 1, 10, 30, tzinfo=UTC)
    assert leg.transport_number == "AZ609"
    assert leg.departure_gate == "B22"
    assert leg.arrival_gate is None


def test_transportation_local_times_use_endpoint_timezones() -> None:
    leg = Transportation.from_dict(load_fixture("transportations.json")["results"][0])

    assert leg.departure_local == datetime(2026, 5, 31, 18, 30, tzinfo=ZoneInfo("America/New_York"))
    assert leg.departure_local is not None
    assert leg.departure_local.hour == 18
    assert leg.arrival_local is not None
    assert leg.arrival_local.hour == 12  # 10:30Z is 12:30 in Rome (CEST)


def test_transportation_is_flight() -> None:
    leg = Transportation.from_dict(load_fixture("transportations.json")["results"][0])

    assert leg.is_flight is True
    assert Transportation.from_dict({"id": 1, "transportation_type": "train"}).is_flight is False


def test_invalid_timezone_falls_back_to_utc() -> None:
    leg = Transportation.from_dict(
        {
            "id": 1,
            "departure_at": "2026-05-31T22:30:00Z",
            "departure_timezone": "Not/AZone",
        }
    )

    assert leg.departure_local is not None
    assert leg.departure_local.utcoffset() is not None
    assert leg.departure_local.utcoffset().total_seconds() == 0  # type: ignore[union-attr]


def test_hosting_parses_stay_details() -> None:
    stay = Hosting.from_dict(load_fixture("hostings.json")["results"][0])

    assert stay.trip == 42
    assert stay.starts_at == datetime(2026, 6, 1, 14, 0, tzinfo=UTC)
    assert stay.ends_at == datetime(2026, 6, 5, 11, 0, tzinfo=UTC)
    assert stay.latitude == 41.9054
    assert stay.provider_reservation_code == "ABC123"
    assert stay.starts_local is not None
    assert stay.starts_local.hour == 16  # 14:00Z is 16:00 in Rome (CEST)


def test_activity_parses_checked_and_all_day() -> None:
    activity = Activity.from_dict(load_fixture("activities.json")["results"][0])

    assert activity.name == "Colosseum Tour"
    assert activity.activity_type == "tour"
    assert activity.checked is False
    assert activity.all_day is False
    assert activity.starts_at == datetime(2026, 6, 3, 9, 0, tzinfo=UTC)


def test_naive_timestamps_are_treated_as_utc() -> None:
    activity = Activity.from_dict({"id": 1, "starts_at": "2026-06-03T09:00:00"})

    assert activity.starts_at == datetime(2026, 6, 3, 9, 0, tzinfo=UTC)


def test_offset_timestamps_are_normalised_to_utc() -> None:
    activity = Activity.from_dict({"id": 1, "starts_at": "2026-06-03T11:00:00+02:00"})

    assert activity.starts_at == datetime(2026, 6, 3, 9, 0, tzinfo=UTC)
    assert activity.starts_at is not None
    assert activity.starts_at.tzinfo == UTC


def test_missing_timezone_localizes_to_utc() -> None:
    stay = Hosting.from_dict({"id": 1, "ends_at": "2026-06-05T11:00:00Z"})

    assert stay.ends_local == datetime(2026, 6, 5, 11, 0, tzinfo=UTC)


def test_activity_local_times_use_its_timezone() -> None:
    activity = Activity.from_dict(load_fixture("activities.json")["results"][0])

    assert activity.starts_local is not None
    assert activity.starts_local.hour == 11  # 09:00Z is 11:00 in Rome (CEST)
    assert activity.ends_local is not None
    assert activity.ends_local.hour == 13


# --- full API surface ---------------------------------------------------------


def test_owner_object_parses_to_user_summary() -> None:
    stay = Hosting.from_dict(payloads.HOSTING)

    assert stay.owner == UserSummary(id=1, name="Test User", email="test@example.com")
    assert stay.price == 1200
    assert stay.currency == "EUR"
    assert stay.created_at == datetime(2026, 3, 17, 14, 30, tzinfo=UTC)


def test_owner_given_as_a_bare_id_still_parses() -> None:
    leg = Transportation.from_dict({"id": 1, "owner": 7})
    document = Document.from_dict(payloads.TRIP_DOCUMENT)

    assert leg.owner == UserSummary(id=7)
    assert document.owner == UserSummary(id=1)


def test_profile_parses_preferences_and_subscription() -> None:
    user = User.from_dict(payloads.PROFILE)

    assert user.is_premium is False
    assert user.language == "en"
    assert user.last_activity_date == datetime(2026, 3, 17, 14, 30, tzinfo=UTC)
    assert user.calendar_trips_all_day is True
    assert user.notifications_flights_general_enabled is True


def test_collaborator_permissions_default_to_no_access() -> None:
    collaborator = Collaborator.from_dict({"id": 3, "joined": False})

    assert collaborator.permissions == CollaboratorPermissions()
    assert collaborator.permissions.can_edit is False
    assert collaborator.joined is False


def test_pending_favorite_keeps_inviter() -> None:
    favorite = Favorite.from_dict(
        {**payloads.FAVORITE, "pending": True, "inviter": {"id": 9, "name": "Inviter"}}
    )

    assert favorite.pending is True
    assert favorite.inviter == UserSummary(id=9, name="Inviter")


def test_document_parents_accept_ids_or_objects() -> None:
    document = Document.from_dict(
        {**payloads.TRIP_DOCUMENT, "activities": [{"id": 202, "name": "Tour"}], "hostings": [101]}
    )

    assert document.activity_ids == [202]
    assert document.hosting_ids == [101]
    assert document.transportation_ids == []


def test_email_detail_includes_attachments() -> None:
    email = BookingEmail.from_dict(payloads.EMAIL_DETAIL)

    assert email.attachments[0].mail_content_type == "application/pdf"
    assert email.attachments[0].binary is True
    assert email.date == datetime(2026, 3, 17, 9, 30, tzinfo=UTC)


def test_trip_parses_full_detail() -> None:
    trip = Trip.from_dict(payloads.TRIP)

    assert trip.internal_identifier == "trip_42_local"
    assert trip.cover_gradient == 3
    assert trip.collaborators == 2
