"""Behaviour every authenticated call shares: errors, empty bodies and encoding."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone
from typing import Any

import aiohttp
import pytest

from aiotripsy import (
    TokenAuth,
    TripsyAuthenticationError,
    TripsyClient,
    TripsyForbiddenError,
    TripsyNotFoundError,
    TripsyResponseError,
    TripsyValidationError,
)

from .conftest import FakeTripsy
from .payloads import TRIP


@pytest.fixture
def client(session: aiohttp.ClientSession, fake: FakeTripsy) -> TripsyClient:
    return TripsyClient(TokenAuth(session, "secret-token", host=fake.url))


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


async def test_empty_200_on_create_means_duplicate(client: TripsyClient, fake: FakeTripsy) -> None:
    # Tripsy answers a create with a reused internal_identifier with an empty 200.
    fake.add("POST", "/v1/trips", status=200, text="", content_type="text/plain")

    assert (
        await client.async_create_trip({"name": "Italy", "internal_identifier": "abc123"}) is None
    )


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
    fake.add("PUT", "/v1/trips/42", status=405, json_body={"detail": "Method not allowed."})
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
