from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pytest

from aiotripsy.models import (
    Activity,
    AutomationEmail,
    BookingEmail,
    Category,
    Collaborator,
    CollaboratorPermissions,
    Document,
    DocumentDownload,
    Expense,
    Favorite,
    Hosting,
    Transportation,
    Trip,
    UploadTicket,
    User,
    UserSummary,
    _Placement,
    _TripsyModel,
)

from . import payloads


def test_user_parses_identity_fields() -> None:
    user = User.from_dict(payloads.PROFILE)

    assert user.id == 1
    assert user.name == "Test User"
    assert user.email == "test@example.com"
    assert user.timezone == "America/Sao_Paulo"


def test_trip_parses_dates_and_timezone() -> None:
    trip = Trip.from_dict(payloads.TRIP)

    assert trip.id == 42
    assert trip.name == "Italy"
    assert trip.timezone == "Europe/Rome"
    assert trip.dates == (date(2026, 6, 1), date(2026, 6, 15))


def test_trip_without_dates_ignores_stored_dates() -> None:
    # The API docs say has_dates=false is authoritative over starts_at/ends_at.
    trip = Trip.from_dict(payloads.TRIP_UNDATED)

    assert trip.has_dates is False
    assert trip.dates is None


def test_unknown_fields_are_ignored() -> None:
    trip = Trip.from_dict(payloads.TRIP_UNDATED)

    assert trip.id == 43


def test_minimal_payload_parses_with_defaults() -> None:
    trip = Trip.from_dict({"id": 5})

    assert trip.name == ""
    assert trip.timezone is None
    assert trip.dates is None


def test_transportation_times_are_utc_aware() -> None:
    leg = Transportation.from_dict(payloads.TRANSPORTATION)

    assert leg.departure_at == datetime(2026, 5, 31, 22, 30, tzinfo=UTC)
    assert leg.arrival_at == datetime(2026, 6, 1, 10, 30, tzinfo=UTC)
    assert leg.transport_number == "AZ609"
    assert leg.departure_gate == "B22"
    assert leg.arrival_gate is None


def test_transportation_local_times_use_endpoint_timezones() -> None:
    leg = Transportation.from_dict(payloads.TRANSPORTATION)

    assert leg.departure_local == datetime(2026, 5, 31, 18, 30, tzinfo=ZoneInfo("America/New_York"))
    assert leg.departure_local is not None
    assert leg.departure_local.hour == 18
    assert leg.arrival_local is not None
    assert leg.arrival_local.hour == 12  # 10:30Z is 12:30 in Rome (CEST)


def test_transportation_is_flight() -> None:
    leg = Transportation.from_dict(payloads.TRANSPORTATION)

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
    stay = Hosting.from_dict(payloads.HOSTING)

    assert stay.trip == 42
    assert stay.starts_at == datetime(2026, 6, 1, 14, 0, tzinfo=UTC)
    assert stay.ends_at == datetime(2026, 6, 5, 11, 0, tzinfo=UTC)
    assert stay.latitude == 41.9054
    assert stay.provider_reservation_code == "ABC123"
    assert stay.starts_local is not None
    assert stay.starts_local.hour == 16  # 14:00Z is 16:00 in Rome (CEST)


def test_activity_parses_checked_and_all_day() -> None:
    activity = Activity.from_dict(payloads.ACTIVITY)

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
    activity = Activity.from_dict(payloads.ACTIVITY)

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
    assert trip.collaborators_count == 2


def test_empty_timestamps_read_as_missing() -> None:
    activity = Activity.from_dict({"id": 1, "starts_at": "", "ends_at": "2026-06-03T11:00:00Z"})

    assert activity.starts_at is None
    assert activity.ends_at == datetime(2026, 6, 3, 11, 0, tzinfo=UTC)


def test_secret_urls_and_tokens_stay_out_of_repr() -> None:
    download = DocumentDownload.from_dict(payloads.DOCUMENT_DOWNLOAD)
    ticket = UploadTicket.from_dict({**payloads.PUBLIC_UPLOAD, "upload_token": "receipt-1"})
    document = Document.from_dict(payloads.TRIP_DOCUMENT)
    user = User.from_dict(payloads.PROFILE)

    for model, secret in [
        (download, "SIGNED_PARAMETERS"),
        (ticket, "upload/abc"),
        (ticket, "receipt-1"),
        (document, "SIGNED"),
        (user, "abc123"),
        (user, "anon_testuser"),
    ]:
        assert secret not in repr(model)
    assert ticket.upload_token == "receipt-1"


def test_every_owner_is_a_user_summary() -> None:
    assert Trip.from_dict(payloads.TRIP).owner == UserSummary(id=1)
    assert Expense.from_dict(payloads.EXPENSE).owner == UserSummary(id=1)
    assert Category.from_dict(payloads.CATEGORY).owner == UserSummary(id=1)


def test_trip_collaborator_count_reads_either_field() -> None:
    assert Trip.from_dict({"id": 1, "collaborators": 3}).collaborators_count == 3
    assert Trip.from_dict({"id": 1, "collaborators_count": 2}).collaborators_count == 2


def test_booking_secrets_stay_out_of_repr() -> None:
    leg = Transportation.from_dict(
        {"id": 1, "provider_reservation_code": "PNR123", "provider_url": "https://x/MAGIC"}
    )
    stay = Hosting.from_dict(payloads.HOSTING)
    activity = Activity.from_dict({"id": 1, "provider_reservation_code": "ACT999"})
    email = BookingEmail.from_dict(
        {
            "id": 1,
            "content": "<a href='https://manage/MAGIC'>",
            "body_preview": "Booking PREVIEW",
            "attachments": [{"id": 2, "payload": "BASE64PASS"}],
        }
    )
    inbox = AutomationEmail.from_dict({"id": 1, "content": "INBOX", "body_preview": "PEEK"})
    link = Document.from_dict({"id": 1, "url": "https://share/LINKSECRET"})
    ticket = UploadTicket.from_dict(
        {"upload_url": "https://s3/x", "headers": {"x-amz-meta-receipt": "RECEIPT"}}
    )

    for model, secret in [
        (leg, "PNR123"),
        (leg, "MAGIC"),
        (stay, "ABC123"),
        (activity, "ACT999"),
        (email, "MAGIC"),
        (email, "PREVIEW"),
        (email, "BASE64PASS"),
        (inbox, "INBOX"),
        (inbox, "PEEK"),
        (link, "LINKSECRET"),
        (ticket, "RECEIPT"),
    ]:
        assert secret not in repr(model)
    assert leg.provider_reservation_code == "PNR123"


def test_crafted_timezone_falls_back_to_utc() -> None:
    leg = Transportation.from_dict(
        {"id": 1, "departure_at": "2026-05-31T22:30:00Z", "departure_timezone": "a/" * 500 + "b"}
    )

    assert leg.departure_local is not None
    assert leg.departure_local.utcoffset() == timedelta(0)


@pytest.mark.parametrize(
    "name",
    ["America/Argentina/Buenos_Aires", "Etc/GMT+5", "America/Port-au-Prince", "UTC", "EST5EDT"],
)
def test_real_timezone_names_still_localize(name: str) -> None:
    try:
        ZoneInfo(name)
    except ZoneInfoNotFoundError:
        # Some systems leave out legacy names, such as Ubuntu without tzdata-legacy.
        pytest.skip(f"{name} is not in this system's time zone database")
    activity = Activity.from_dict({"id": 1, "starts_at": "2026-06-03T09:00:00Z", "timezone": name})

    assert activity.starts_local is not None
    assert activity.starts_local.tzinfo == ZoneInfo(name)


def test_empty_trip_dates_read_as_missing() -> None:
    trip = Trip.from_dict({"id": 1, "starts_at": "", "ends_at": "2026-06-15"})

    assert trip.starts_at is None
    assert trip.ends_at == date(2026, 6, 15)
    assert trip.dates is None


def test_missing_times_have_no_local_time() -> None:
    activity = Activity.from_dict({"id": 1, "timezone": "Europe/Rome"})

    assert activity.starts_local is None


def test_placement_ignores_entries_without_an_id() -> None:
    document = Document.from_dict({"id": 1, "hostings": [101, "junk", {"name": "x"}, True]})

    assert document.hosting_ids == [101]


@pytest.mark.parametrize(
    "data",
    [
        {"id": 1, "hidden": "false"},  # would read as True
        {"id": True},
        {"id": 1.5},
        {"id": "7"},
        {"id": 1, "owner": True},  # would read as user 1
    ],
    ids=["string bool", "bool id", "float id", "string id", "bool owner"],
)
def test_wrongly_typed_scalars_are_rejected_not_coerced(data: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="invalid value"):
        Trip.from_dict(data)


def test_placement_fields_come_from_the_mixin() -> None:
    @dataclass(frozen=True, kw_only=True)
    class Attached(_Placement, _TripsyModel):
        id: int

    attached = Attached.from_dict({"id": 1, "hostings": [{"id": 4}]})

    assert attached.hosting_ids == [4]
    assert attached.activity_ids == []
    assert attached.transportation_ids == []


@pytest.mark.parametrize(
    ("at", "zone"),
    [("9999-12-31T23:00:00Z", "Asia/Tokyo"), ("0001-01-01T01:00:00Z", "America/Los_Angeles")],
    ids=["max", "min"],
)
def test_local_time_at_the_ends_of_the_calendar_falls_back_to_utc(at: str, zone: str) -> None:
    activity = Activity.from_dict({"id": 1, "starts_at": at, "timezone": zone})

    assert activity.starts_local == activity.starts_at


@pytest.mark.parametrize("value", ["101", {"id": 4}, 7])
def test_list_fields_reject_other_types(value: object) -> None:
    with pytest.raises(ValueError, match="hostings"):
        Document.from_dict({"id": 1, "hostings": value})


@pytest.mark.parametrize("model", [Transportation, Hosting, Activity])
def test_assigned_users_parse_to_ids(model: type[Transportation | Hosting | Activity]) -> None:
    assert model.from_dict({"id": 1}).assigned_users == []
    assert model.from_dict({"id": 1, "assigned_users": [185, 191]}).assigned_users == [185, 191]
    # Read leniently, like other lists of users: objects give their ID, junk is dropped.
    item = model.from_dict({"id": 1, "assigned_users": [{"id": 185, "name": "A"}, True, "x", 191]})
    assert item.assigned_users == [185, 191]


def test_assigned_users_must_be_a_list() -> None:
    with pytest.raises(ValueError, match="assigned_users"):
        Transportation.from_dict({"id": 1, "assigned_users": 185})


def test_trip_says_whether_a_guest_is_travelling() -> None:
    trip = Trip.from_dict(
        {
            "id": 1,
            "guests": [
                {"id": 1, "permissions": {"is_owner": True, "is_travelling": True}},
                {"id": 2, "permissions": {"is_travelling": False}},
                {"id": 3, "permissions": {}},
                {"id": 4, "permissions": {"is_travelling": "yes"}},
                {"id": 5},
                "junk",
                {"id": True, "permissions": {"is_travelling": True}},
            ],
        }
    )

    assert trip.is_travelling(1) is True
    assert trip.is_travelling(2) is False
    # Unknown rather than a guess when Tripsy doesn't say, or says something odd.
    for user_id in (3, 4, 5, 6):
        assert trip.is_travelling(user_id) is None
    assert Trip.from_dict({"id": 1}).is_travelling(1) is None
    # True == 1 in Python, so a guest with "id": true must not pass for user 1.
    flag = {"id": True, "permissions": {"is_travelling": False}}
    assert Trip.from_dict({"id": 1, "guests": [flag]}).is_travelling(1) is None
