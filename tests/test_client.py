from __future__ import annotations

from datetime import UTC, datetime

import aiohttp
import pytest

from aiotripsy import (
    AbstractAuth,
    TokenAuth,
    TripsyAuthenticationError,
    TripsyClient,
    TripsyConnectionError,
    TripsyResponseError,
    async_login,
)

from . import payloads
from .conftest import FakeTripsy

EMPTY_PAGE: dict[str, object] = {"count": 0, "next": None, "previous": None, "results": []}
SINCE = datetime(2026, 3, 15, tzinfo=UTC)
SINCE_PARAM = "2026-03-15T00:00:00Z"


async def test_get_me_sends_token_header(client: TripsyClient, fake: FakeTripsy) -> None:
    fake.add("GET", "/v1/me", json_body=payloads.PROFILE)

    user = await client.async_get_me()

    assert user.id == 1
    assert fake.requests[0].headers["Authorization"] == "Token secret-token"


async def test_custom_auth_uses_bearer_scheme(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    class OAuth(AbstractAuth):
        async def async_get_access_token(self) -> str:
            return "oauth-access"

    fake.add("GET", "/v1/me", json_body=payloads.PROFILE)

    await TripsyClient(OAuth(session, host=fake.url)).async_get_me()

    assert fake.requests[0].headers["Authorization"] == "Bearer oauth-access"


async def test_get_trips_follows_pagination(client: TripsyClient, fake: FakeTripsy) -> None:
    fake.add(
        "GET",
        "/v2/trips",
        query={"page": "1"},
        json_body=payloads.page(payloads.TRIP, next_url="https://api.tripsy.app/v2/trips?page=2"),
    )
    fake.add(
        "GET", "/v2/trips", query={"page": "2"}, json_body=payloads.page(payloads.TRIP_UNDATED)
    )

    trips = await client.async_get_trips()

    assert [trip.id for trip in trips] == [42, 43]


async def test_get_trips_passes_updated_since_in_utc(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    fake.add(
        "GET", "/v2/trips", query={"page": "1", "updatedSince": SINCE_PARAM}, json_body=EMPTY_PAGE
    )

    trips = await client.async_get_trips(updated_since=SINCE)

    assert trips == []


async def test_get_transportations_for_trip(client: TripsyClient, fake: FakeTripsy) -> None:
    fake.add(
        "GET",
        "/v2/trip/42/transportations",
        query={"page": "1"},
        json_body=payloads.page(payloads.TRANSPORTATION),
    )

    legs = await client.async_get_transportations(42)

    assert legs[0].transport_number == "AZ609"


async def test_get_hostings_for_trip(client: TripsyClient, fake: FakeTripsy) -> None:
    fake.add(
        "GET",
        "/v2/trip/42/hostings",
        query={"page": "1"},
        json_body=payloads.page(payloads.HOSTING),
    )

    stays = await client.async_get_hostings(42)

    assert stays[0].name == "Hotel Eden"


async def test_get_activities_for_trip(client: TripsyClient, fake: FakeTripsy) -> None:
    fake.add(
        "GET",
        "/v2/trip/42/activities",
        query={"page": "1"},
        json_body=payloads.page(payloads.ACTIVITY),
    )

    activities = await client.async_get_activities(42)

    assert activities[0].name == "Colosseum Tour"


@pytest.mark.parametrize(
    ("method_name", "path", "args"),
    [
        ("async_get_deleted_trip_ids", "/v2/trips", ()),
        ("async_get_deleted_transportation_ids", "/v2/trip/42/transportations", (42,)),
        ("async_get_deleted_hosting_ids", "/v2/trip/42/hostings", (42,)),
        ("async_get_deleted_activity_ids", "/v2/trip/42/activities", (42,)),
    ],
)
async def test_get_deleted_ids(
    client: TripsyClient,
    fake: FakeTripsy,
    method_name: str,
    path: str,
    args: tuple[int, ...],
) -> None:
    fake.add(
        "GET",
        path,
        query={"page": "1", "deleted": "true", "updatedSince": SINCE_PARAM},
        json_body=payloads.page({"id": 7}, {"id": 9}),
    )

    ids = await getattr(client, method_name)(*args, SINCE)

    assert ids == [7, 9]


async def test_unauthorized_raises_authentication_error(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    fake.add("GET", "/v1/me", status=401, json_body={"detail": "Invalid token."})

    with pytest.raises(TripsyAuthenticationError):
        await client.async_get_me()


async def test_server_error_raises_connection_error(client: TripsyClient, fake: FakeTripsy) -> None:
    fake.add("GET", "/v1/me", status=502, text="Bad Gateway", content_type="text/plain")

    with pytest.raises(TripsyConnectionError):
        await client.async_get_me()


async def test_unreachable_host_raises_connection_error(session: aiohttp.ClientSession) -> None:
    client = TripsyClient(TokenAuth(session, "t", host="http://127.0.0.1:1"))

    with pytest.raises(TripsyConnectionError):
        await client.async_get_me()


async def test_timeout_raises_connection_error(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    fake.add("GET", "/v1/me", json_body=payloads.PROFILE, delay=1)
    client = TripsyClient(TokenAuth(session, "t", host=fake.url), timeout=0.05)

    with pytest.raises(TripsyConnectionError):
        await client.async_get_me()


async def test_client_error_status_raises_response_error(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    fake.add(
        "GET", "/v2/trip/99/hostings", query={"page": "1"}, status=404, json_body={"detail": "x"}
    )

    with pytest.raises(TripsyResponseError) as err:
        await client.async_get_hostings(99)

    assert err.value.status == 404


async def test_non_json_response_raises_response_error(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    fake.add("GET", "/v1/me", text="<html>nginx</html>", content_type="text/html")

    with pytest.raises(TripsyResponseError):
        await client.async_get_me()


async def test_unexpected_list_shape_raises_response_error(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    fake.add("GET", "/v2/trips", query={"page": "1"}, json_body=[{"id": 1}])

    with pytest.raises(TripsyResponseError):
        await client.async_get_trips()


async def test_pagination_stops_at_page_limit(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    endless = {"count": 1, "next": "more", "previous": None, "results": [{"id": 1}]}
    fake.add("GET", "/v2/trips", query={"page": "1"}, json_body=endless)
    fake.add("GET", "/v2/trips", query={"page": "2"}, json_body=endless)
    client = TripsyClient(TokenAuth(session, "t", host=fake.url), max_pages=2)

    with pytest.raises(TripsyResponseError, match="max_pages=2"):
        await client.async_get_trips()

    assert len(fake.requests) == 2


async def test_login_returns_token(session: aiohttp.ClientSession, fake: FakeTripsy) -> None:
    fake.add("POST", "/auth", json_body={"token": "new-token"})

    token = await async_login(session, "test@example.com", "hunter2", host=fake.url)

    assert token == "new-token"
    assert fake.requests[0].json == {"username": "test@example.com", "password": "hunter2"}
    assert "Authorization" not in fake.requests[0].headers


async def test_login_with_bad_credentials_raises_authentication_error(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    fake.add(
        "POST",
        "/auth",
        status=400,
        json_body={"non_field_errors": ["Unable to log in with provided credentials."]},
    )

    with pytest.raises(TripsyAuthenticationError):
        await async_login(session, "test@example.com", "wrong", host=fake.url)


async def test_login_response_without_token_raises_response_error(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    fake.add("POST", "/auth", json_body={})

    with pytest.raises(TripsyResponseError):
        await async_login(session, "test@example.com", "hunter2", host=fake.url)


async def test_naive_updated_since_is_treated_as_utc(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    fake.add(
        "GET", "/v2/trips", query={"page": "1", "updatedSince": SINCE_PARAM}, json_body=EMPTY_PAGE
    )

    trips = await client.async_get_trips(updated_since=datetime(2026, 3, 15))

    assert trips == []


async def test_login_server_error_raises_connection_error(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    fake.add("POST", "/auth", status=503, text="down", content_type="text/plain")

    with pytest.raises(TripsyConnectionError):
        await async_login(session, "test@example.com", "hunter2", host=fake.url)


async def test_login_unreachable_raises_connection_error(session: aiohttp.ClientSession) -> None:
    with pytest.raises(TripsyConnectionError):
        await async_login(session, "a", "b", host="http://127.0.0.1:1")


async def test_login_non_json_raises_response_error(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    fake.add("POST", "/auth", text="<html/>", content_type="text/html")

    with pytest.raises(TripsyResponseError):
        await async_login(session, "a", "b", host=fake.url)


async def test_login_unexpected_status_raises_response_error(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    fake.add("POST", "/auth", status=404, json_body={"detail": "Not found."})

    with pytest.raises(TripsyResponseError) as err:
        await async_login(session, "a", "b", host=fake.url)

    assert err.value.status == 404


@pytest.mark.parametrize("max_pages", [0, -1])
async def test_max_pages_must_allow_at_least_one_page(
    session: aiohttp.ClientSession, max_pages: int
) -> None:
    with pytest.raises(ValueError, match="max_pages"):
        TripsyClient(TokenAuth(session, "t"), max_pages=max_pages)
