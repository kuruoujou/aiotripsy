from __future__ import annotations

import aiohttp
import pytest

from aiotripsy import (
    TripsyAuthenticationError,
    TripsyConnectionError,
    TripsyResponseError,
    TripsyValidationError,
    async_register_client,
)

from .conftest import FakeTripsy

REDIRECT = "https://my.home-assistant.io/redirect/oauth"


async def test_register_client_returns_client_id(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    fake.add("POST", "/o/register/", status=201, json_body={"client_id": "abc123"})

    client_id = await async_register_client(
        session, client_name="Home Assistant", redirect_uris=[REDIRECT], host=fake.url
    )

    assert client_id == "abc123"


async def test_register_client_requests_a_public_pkce_client(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    fake.add("POST", "/o/register/", status=201, json_body={"client_id": "abc123"})

    await async_register_client(
        session, client_name="Home Assistant", redirect_uris=[REDIRECT], host=fake.url
    )

    body = fake.requests[0].json
    assert body["client_name"] == "Home Assistant"
    assert body["redirect_uris"] == [REDIRECT]
    assert body["token_endpoint_auth_method"] == "none"
    assert body["grant_types"] == ["authorization_code", "refresh_token"]
    assert body["response_types"] == ["code"]
    assert "Authorization" not in fake.requests[0].headers


async def test_register_client_rejection_raises_response_error_with_reason(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    fake.add(
        "POST",
        "/o/register/",
        status=400,
        json_body={"error": "invalid_redirect_uri", "error_description": "Bad redirect."},
    )

    with pytest.raises(TripsyValidationError, match="invalid_redirect_uri") as err:
        await async_register_client(
            session, client_name="HA", redirect_uris=["nope"], host=fake.url
        )

    assert err.value.status == 400


async def test_register_client_server_error_raises_connection_error(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    fake.add("POST", "/o/register/", status=503, text="down", content_type="text/plain")

    with pytest.raises(TripsyConnectionError):
        await async_register_client(
            session, client_name="HA", redirect_uris=[REDIRECT], host=fake.url
        )


async def test_register_client_unreachable_raises_connection_error(
    session: aiohttp.ClientSession,
) -> None:
    with pytest.raises(TripsyConnectionError):
        await async_register_client(
            session, client_name="HA", redirect_uris=[REDIRECT], host="http://127.0.0.1:1"
        )


async def test_register_client_without_client_id_raises_response_error(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    fake.add("POST", "/o/register/", status=201, json_body={"client_name": "HA"})

    with pytest.raises(TripsyResponseError):
        await async_register_client(
            session, client_name="HA", redirect_uris=[REDIRECT], host=fake.url
        )


async def test_register_client_non_json_raises_response_error(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    fake.add("POST", "/o/register/", text="<html/>", content_type="text/html")

    with pytest.raises(TripsyResponseError):
        await async_register_client(
            session, client_name="HA", redirect_uris=[REDIRECT], host=fake.url
        )


async def test_register_client_reads_json_regardless_of_content_type(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    fake.add(
        "POST", "/o/register/", status=201, text='{"client_id": "abc"}', content_type="text/plain"
    )

    assert (
        await async_register_client(
            session, client_name="HA", redirect_uris=[REDIRECT], host=fake.url
        )
        == "abc"
    )


async def test_register_client_unauthorized_raises_authentication_error(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    fake.add("POST", "/o/register/", status=401, json_body={"error": "invalid_client"})

    with pytest.raises(TripsyAuthenticationError):
        await async_register_client(
            session, client_name="HA", redirect_uris=[REDIRECT], host=fake.url
        )


async def test_register_client_does_not_follow_redirects(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    fake.add("POST", "/o/register/", status=308, text="", headers={"Location": f"{fake.url}/x"})

    with pytest.raises(TripsyResponseError, match="308"):
        await async_register_client(
            session, client_name="HA", redirect_uris=[REDIRECT], host=fake.url
        )

    assert [r.path for r in fake.requests] == ["/o/register/"]
