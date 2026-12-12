"""Behaviour every authenticated call shares: errors, empty bodies and encoding."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Any

import pytest

from aiotripsy import (
    TripsyAuthenticationError,
    TripsyClient,
    TripsyConnectionError,
    TripsyDuplicateError,
    TripsyError,
    TripsyForbiddenError,
    TripsyNotFoundError,
    TripsyResponseError,
    TripsyValidationError,
)

from .conftest import FakeTripsy
from .payloads import TRIP


async def test_validation_error_keeps_field_errors(client: TripsyClient, fake: FakeTripsy) -> None:
    errors = {"name": ["This field is required."]}
    fake.add("POST", "/v1/trips", status=400, json_body=errors)

    with pytest.raises(TripsyValidationError) as err:
        await client.async_create_trip({"description": "no name"})

    assert err.value.status == 400
    assert err.value.errors == errors
    assert isinstance(err.value, TripsyResponseError)


async def test_forbidden_raises_forbidden_error(client: TripsyClient, fake: FakeTripsy) -> None:
    fake.add("DELETE", "/v1/trips/42", status=403, json_body={"detail": "Nope."})

    with pytest.raises(TripsyForbiddenError) as err:
        await client.async_delete_trip(42)

    assert err.value.status == 403


async def test_not_found_raises_not_found_error(client: TripsyClient, fake: FakeTripsy) -> None:
    fake.add("GET", "/v1/trips/9", status=404, json_body={"detail": "Not found."})

    with pytest.raises(TripsyNotFoundError):
        await client.async_get_trip(9)


async def test_no_content_returns_none(client: TripsyClient, fake: FakeTripsy) -> None:
    fake.add("DELETE", "/v1/trips/42", status=204, text="", content_type="text/plain")

    await client.async_delete_trip(42)

    assert fake.requests[0].method == "DELETE"


@pytest.mark.parametrize(
    ("path", "call"),
    [
        ("/v1/trips", lambda c: c.async_create_trip({"internal_identifier": "abc"})),
        (
            "/v1/trip/42/transportations",
            lambda c: c.async_create_transportation(42, {"internal_identifier": "abc"}),
        ),
        (
            "/v1/trip/42/hostings",
            lambda c: c.async_create_hosting(42, {"internal_identifier": "a"}),
        ),
        (
            "/v1/trip/42/activities",
            lambda c: c.async_create_activity(42, {"internal_identifier": "abc"}),
        ),
        ("/v1/categories", lambda c: c.async_create_category({"slug": "food"})),
    ],
    ids=["trip", "transportation", "hosting", "activity", "category"],
)
async def test_empty_200_on_create_raises_duplicate_error(
    client: TripsyClient,
    fake: FakeTripsy,
    path: str,
    call: Callable[[TripsyClient], Awaitable[object]],
) -> None:
    # Tripsy answers a create with a reused internal_identifier (or slug) with an empty 200.
    fake.add("POST", path, status=200, text="", content_type="text/plain")

    with pytest.raises(TripsyDuplicateError, match=path) as err:
        await call(client)

    assert isinstance(err.value, TripsyError)
    assert not isinstance(err.value, TripsyResponseError)


async def test_empty_body_where_an_object_is_required_raises(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    fake.add("GET", "/v1/trips/42", status=200, text="", content_type="text/plain")

    with pytest.raises(TripsyResponseError):
        await client.async_get_trip(42)


async def test_unauthorized_on_write_raises_authentication_error(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    fake.add("PATCH", "/v1/trips/42", status=401, json_body={"detail": "Invalid token."})

    with pytest.raises(TripsyAuthenticationError):
        await client.async_update_trip(42, {"name": "x"})


async def test_dates_and_datetimes_are_encoded_as_tripsy_expects(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    fake.add("POST", "/v1/trip/42/expenses", status=201, json_body={"id": 1})
    fake.add("POST", "/v1/trips", status=201, json_body=TRIP)
    sao_paulo = timezone(timedelta(hours=-3))

    await client.async_create_expense(
        42, {"title": "Dinner", "date": datetime(2026, 6, 3, 17, 0, tzinfo=sao_paulo)}
    )
    await client.async_create_trip(
        {"name": "Italy", "starts_at": date(2026, 6, 1), "ends_at": date(2026, 6, 15)}
    )

    assert fake.requests[0].json["date"] == "2026-06-03T20:00:00Z"
    assert fake.requests[1].json["starts_at"] == "2026-06-01"


async def test_naive_datetimes_in_bodies_are_treated_as_utc(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    fake.add("POST", "/v1/trip/42/expenses", status=201, json_body={"id": 1})

    await client.async_create_expense(42, {"date": datetime(2026, 6, 3, 20, 0)})

    assert fake.requests[0].json["date"] == "2026-06-03T20:00:00Z"


async def test_utc_datetimes_round_trip(client: TripsyClient, fake: FakeTripsy) -> None:
    fake.add("POST", "/v1/trip/42/expenses", status=201, json_body={"id": 1})

    await client.async_create_expense(42, {"date": datetime(2026, 6, 3, 20, 0, tzinfo=UTC)})

    assert fake.requests[0].json["date"] == "2026-06-03T20:00:00Z"


async def test_non_integer_ids_are_rejected_before_any_request(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    with pytest.raises(ValueError, match="integer"):
        await client.async_get_trip("../me")  # type: ignore[arg-type]

    assert fake.requests == []


async def test_nested_lists_are_encoded(client: TripsyClient, fake: FakeTripsy) -> None:
    fake.add("POST", "/v1/trips", status=201, json_body=TRIP)

    await client.async_create_trip(
        {
            "name": "Italy",
            "guest_invites": [{"user_id": 2, "permissions": {"read_only": True}}],
            "starts_at": date(2026, 6, 1),
        }
    )

    assert fake.requests[0].json["guest_invites"] == [
        {"user_id": 2, "permissions": {"read_only": True}}
    ]


async def test_other_client_errors_keep_their_status(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    fake.add("PATCH", "/v1/trips/42", status=405, json_body={"detail": "Method not allowed."})

    with pytest.raises(TripsyResponseError) as err:
        await client.async_update_trip(42, {"name": "x"})

    assert type(err.value) is TripsyResponseError
    assert err.value.status == 405


@pytest.mark.parametrize(
    ("method", "path", "call"),
    [
        ("GET", "/v1/trips/42", lambda c: c.async_get_trip(42)),
        ("GET", "/v1/categories", lambda c: c.async_get_categories()),
        (
            "PATCH",
            "/v1/trip/42/collaborator/2/permissions",
            lambda c: c.async_update_collaborator_permissions(42, 2, {"can_edit": True}),
        ),
    ],
    ids=["object", "results envelope", "permissions envelope"],
)
async def test_unexpected_response_shapes_raise(
    client: TripsyClient, fake: FakeTripsy, method: str, path: str, call: Any
) -> None:
    fake.add(method, path, json_body=[1, 2])

    with pytest.raises(TripsyResponseError):
        await call(client)


async def test_forbidden_keeps_tripsys_explanation(client: TripsyClient, fake: FakeTripsy) -> None:
    detail = "Trip owner needs an active Pro subscription."
    fake.add(
        "GET",
        "/v2/trip/42/documents",
        query={"page": "1"},
        status=403,
        json_body={"detail": detail},
    )

    with pytest.raises(TripsyForbiddenError) as err:
        await client.async_get_documents(42)

    assert err.value.body == {"detail": detail}
    assert "GET /v2/trip/42/documents" in str(err.value)
    assert detail in str(err.value)


async def test_long_server_messages_are_truncated(client: TripsyClient, fake: FakeTripsy) -> None:
    fake.add("GET", "/v1/trips/9", status=404, json_body={"detail": "x" * 5000})

    with pytest.raises(TripsyNotFoundError) as err:
        await client.async_get_trip(9)

    assert "x" * 200 + "…" in str(err.value)
    assert "x" * 201 not in str(err.value)


async def test_list_shaped_validation_errors_are_kept(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    fake.add("POST", "/v1/guests/invite", status=400, json_body=["Trip is full"])

    with pytest.raises(TripsyValidationError) as err:
        await client.async_invite_guest(42, "a@example.com")

    assert err.value.errors == {"non_field_errors": ["Trip is full"]}
    assert "Trip is full" in str(err.value)


async def test_server_errors_keep_their_status(client: TripsyClient, fake: FakeTripsy) -> None:
    fake.add("GET", "/v1/me", status=503, text="maintenance", content_type="text/plain")

    with pytest.raises(TripsyConnectionError) as err:
        await client.async_get_me()

    assert err.value.status == 503


async def test_non_utf8_error_pages_still_map_by_status(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    # A proxy's latin-1 error page with no charset must not crash decoding.
    fake.add("GET", "/v1/me", status=502, body=b"caf\xe9", content_type="text/html")

    with pytest.raises(TripsyConnectionError):
        await client.async_get_me()


async def test_unparseable_items_raise_response_error(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    # A result without its required id.
    fake.add(
        "GET",
        "/v2/trips",
        query={"page": "1"},
        json_body={"next": None, "results": [{"name": "x"}]},
    )

    with pytest.raises(TripsyResponseError):
        await client.async_get_trips()


@pytest.mark.parametrize(
    "results",
    [[{"id": 1}, "junk"], [{"id": "seven"}]],
    ids=["non-object item", "non-integer deleted id"],
)
async def test_malformed_list_entries_raise_instead_of_being_dropped(
    client: TripsyClient, fake: FakeTripsy, results: list[object]
) -> None:
    query = {"page": "1", "deleted": "true"}
    fake.add("GET", "/v2/trips", query=query, json_body={"next": None, "results": results})

    with pytest.raises(TripsyResponseError):
        await client.async_get_deleted_trip_ids()


async def test_paginated_categories_raise_rather_than_drop_pages(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    fake.add("GET", "/v1/categories", json_body={"next": "page2", "results": []})

    with pytest.raises(TripsyResponseError, match="paginat"):
        await client.async_get_categories()


@pytest.mark.parametrize("key", ["starts_at", "ends_at"])
@pytest.mark.parametrize(
    "call",
    [
        lambda c, fields: c.async_create_trip(fields),
        lambda c, fields: c.async_update_trip(42, fields),
    ],
    ids=["create", "update"],
)
async def test_datetime_for_a_trip_date_is_rejected(
    client: TripsyClient, fake: FakeTripsy, key: str, call: Any
) -> None:
    # Sending it as a UTC timestamp would move the day for zones east of UTC.
    fields = {key: datetime(2026, 6, 1, tzinfo=UTC)}

    with pytest.raises(TypeError, match=key):
        await call(client, fields)

    assert fake.requests == []


async def test_deeply_nested_json_is_a_response_error(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    fake.add("GET", "/v1/me", text="[" * 100_000)

    with pytest.raises(TripsyResponseError):
        await client.async_get_me()


async def test_unknown_charset_still_maps_by_status(client: TripsyClient, fake: FakeTripsy) -> None:
    fake.add(
        "GET",
        "/v1/me",
        status=404,
        body=b"gone",
        headers={"Content-Type": "text/plain; charset=bogus"},
    )

    with pytest.raises(TripsyNotFoundError, match="gone"):
        await client.async_get_me()


@pytest.mark.parametrize(
    ("body", "errors"),
    [("Bad request.", {"non_field_errors": ["Bad request."]}), (None, {})],
    ids=["bare string", "no body"],
)
async def test_validation_errors_without_field_names(
    client: TripsyClient, fake: FakeTripsy, body: str | None, errors: dict[str, Any]
) -> None:
    if body is None:
        fake.add("POST", "/v1/trips", status=400, text="")
    else:
        fake.add("POST", "/v1/trips", status=400, json_body=body)

    with pytest.raises(TripsyValidationError) as err:
        await client.async_create_trip({"name": "x"})

    assert err.value.errors == errors


async def test_create_expense_requires_the_created_expense(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    # Expenses have no internal_identifier, so an empty 200 is not a duplicate.
    fake.add("POST", "/v1/trip/42/expenses", text="")

    with pytest.raises(TripsyResponseError):
        await client.async_create_expense(42, {"title": "Dinner"})


@pytest.mark.parametrize(
    "bad",
    [
        {"starts_at": "not a date"},
        {"hidden": "false"},
        {"id": True},
        {"guests": "101"},
    ],
    ids=["date", "bool", "int", "list"],
)
async def test_unreadable_fields_raise_response_error(
    client: TripsyClient, fake: FakeTripsy, bad: dict[str, object]
) -> None:
    fake.add("GET", "/v1/trips/42", json_body={**TRIP, **bad})

    with pytest.raises(TripsyResponseError, match="could not parse"):
        await client.async_get_trip(42)
