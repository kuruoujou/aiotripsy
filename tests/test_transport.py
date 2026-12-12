"""Timeouts, response size limits and connection error reporting for every request path."""

from __future__ import annotations

import asyncio
import logging
import traceback
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

import aiohttp
import pytest
from yarl import URL

from aiotripsy import (
    TokenAuth,
    TripsyClient,
    TripsyConnectionError,
    TripsyResponseError,
    UploadTicket,
    _http,
    async_login,
    async_register_client,
    async_upload_to_storage,
)

from . import payloads
from .conftest import FakeTripsy

SIGNATURE = "SIGNATURE-abc123"


@pytest.fixture
async def short_session() -> AsyncIterator[aiohttp.ClientSession]:
    """A session whose own timeout is far shorter than the server's delay."""
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=0.1)) as session:
        yield session


# --- the session's timeout never overrides aiotripsy's --------------------------------


async def test_upload_without_a_total_limit_outlasts_the_session_timeout(
    short_session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    fake.add("PUT", "/s3/put", text="", delay=0.3)
    ticket = UploadTicket(upload_url=f"{fake.url}/s3/put")

    await async_upload_to_storage(short_session, ticket, b"data", timeout=None)

    assert fake.requests[0].body == b"data"


async def test_client_timeout_is_not_capped_by_the_session(
    short_session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    fake.add("GET", "/v1/me", json_body=payloads.PROFILE, delay=0.3)
    client = TripsyClient(TokenAuth(short_session, "t", host=fake.url), timeout=5)

    user = await client.async_get_me()

    assert user.id == 1


PublicCall = Callable[[aiohttp.ClientSession, str], Awaitable[object]]


@pytest.mark.parametrize(
    ("path", "response", "call"),
    [
        ("/auth", {"token": "t"}, lambda s, h: async_login(s, "a", "pw", host=h, timeout=5)),
        (
            "/o/register/",
            {"client_id": "c"},
            lambda s, h: async_register_client(
                s, client_name="HA", redirect_uris=["https://x/cb"], host=h, timeout=5
            ),
        ),
    ],
    ids=["public", "oauth"],
)
async def test_public_timeouts_are_not_capped_by_the_session(
    short_session: aiohttp.ClientSession,
    fake: FakeTripsy,
    path: str,
    response: dict[str, str],
    call: PublicCall,
) -> None:
    fake.add("POST", path, json_body=response, delay=0.3)

    await call(short_session, fake.url)


async def test_a_longer_timeout_is_not_cut_short_by_the_idle_limit(
    session: aiohttp.ClientSession, fake: FakeTripsy, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_http, "SOCK_READ_TIMEOUT", 0.1)
    monkeypatch.setattr(_http, "CONNECT_TIMEOUT", 0.1)
    fake.add("GET", "/v1/me", json_body=payloads.PROFILE, delay=0.3)
    client = TripsyClient(TokenAuth(session, "t", host=fake.url), timeout=5)

    user = await client.async_get_me()

    assert user.id == 1


async def test_upload_without_a_total_limit_gives_up_waiting_for_a_connection(
    fake: FakeTripsy, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_http, "CONNECT_TIMEOUT", 0.1)
    fake.add("PUT", "/s3/busy", text="", delay=0.5)
    fake.add("PUT", "/s3/put", text="")
    async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=1)) as one_connection:
        busy = asyncio.create_task(
            async_upload_to_storage(
                one_connection, UploadTicket(upload_url=f"{fake.url}/s3/busy"), b"a", timeout=5
            )
        )
        await asyncio.sleep(0.05)  # let it take the only connection
        ticket = UploadTicket(upload_url=f"{fake.url}/s3/put")
        with pytest.raises(TripsyConnectionError, match="ConnectionTimeoutError"):
            await async_upload_to_storage(one_connection, ticket, b"data", timeout=None)
        await busy


async def test_upload_without_a_total_limit_still_gives_up_on_a_silent_server(
    session: aiohttp.ClientSession, fake: FakeTripsy, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_http, "SOCK_READ_TIMEOUT", 0.1)
    fake.add("PUT", "/s3/put", text="", delay=0.5)
    ticket = UploadTicket(upload_url=f"{fake.url}/s3/put")

    with pytest.raises(TripsyConnectionError, match="TimeoutError"):
        await async_upload_to_storage(session, ticket, b"data", timeout=None)


# --- response size limit ------------------------------------------------------------------


async def test_oversized_response_is_refused(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    client = TripsyClient(TokenAuth(session, "t", host=fake.url), max_response_bytes=100)
    fake.add("GET", "/v1/me", text=" " * 101)

    with pytest.raises(TripsyResponseError, match="larger than 100 bytes"):
        await client.async_get_me()


async def test_response_of_exactly_the_limit_is_read(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    body = b'{"id": 1}'
    client = TripsyClient(TokenAuth(session, "t", host=fake.url), max_response_bytes=len(body))
    fake.add("GET", "/v1/me", body=body)

    user = await client.async_get_me()

    assert user.id == 1


async def test_client_response_limit_defaults_to_32_mib(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    fake.add("GET", "/v1/me", text=" " * (32 * 1024 * 1024 + 1))

    with pytest.raises(TripsyResponseError, match="larger than 33554432 bytes"):
        await TripsyClient(TokenAuth(session, "t", host=fake.url)).async_get_me()


@pytest.mark.parametrize("limit", [0, -1])
async def test_response_limit_must_be_positive(session: aiohttp.ClientSession, limit: int) -> None:
    with pytest.raises(ValueError, match="max_response_bytes"):
        TripsyClient(TokenAuth(session, "t"), max_response_bytes=limit)


async def test_endless_storage_response_is_cut_off(
    session: aiohttp.ClientSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_http, "MAX_RESPONSE_BYTES", 1000)

    async def stream_forever(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"\r\n\r\n")
        writer.write(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n")
        try:
            while True:
                writer.write(b"100\r\n" + b"x" * 256 + b"\r\n")
                await writer.drain()
                await asyncio.sleep(0)
        except (ConnectionError, asyncio.CancelledError):
            pass
        finally:
            writer.close()

    server = await asyncio.start_server(stream_forever, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        ticket = UploadTicket(upload_url=f"http://127.0.0.1:{port}/put?sig={SIGNATURE}")
        with pytest.raises(TripsyResponseError, match="larger than 1000 bytes"):
            await async_upload_to_storage(session, ticket, b"data", timeout=None)
    finally:
        server.close()
        await server.wait_closed()


# --- connection errors: say what failed, never leak a signed URL ---------------------------


def _chain(err: BaseException) -> list[BaseException]:
    seen: list[BaseException] = []
    pending: list[BaseException | None] = [err]
    while pending:
        current = pending.pop()
        if current is None or current in seen:
            continue
        seen.append(current)
        pending.extend((current.__cause__, current.__context__))
    return seen


async def test_connection_error_names_the_failure(
    session: aiohttp.ClientSession, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG, logger="aiotripsy")
    client = TripsyClient(TokenAuth(session, "t", host="http://127.0.0.1:1"))

    with pytest.raises(TripsyConnectionError) as err:
        await client.async_get_me()

    message = str(err.value)
    assert message.startswith("Could not reach Tripsy (GET /v1/me): ClientConnectorError")
    assert "127.0.0.1:1" in message
    assert isinstance(err.value.__cause__, aiohttp.ClientConnectorError)
    assert "GET /v1/me failed after" in caplog.text
    assert "ClientConnectorError" in caplog.text


async def test_timeout_names_the_failure(session: aiohttp.ClientSession, fake: FakeTripsy) -> None:
    fake.add("GET", "/v1/me", json_body=payloads.PROFILE, delay=1)
    client = TripsyClient(TokenAuth(session, "t", host=fake.url), timeout=0.05)

    with pytest.raises(TripsyConnectionError, match=r"\(GET /v1/me\): TimeoutError$"):
        await client.async_get_me()


async def _garbage_server() -> asyncio.Server:
    async def reply_garbage(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"\r\n\r\n")
        writer.write(b"NOT HTTP AT ALL\r\n\r\n")
        await writer.drain()
        writer.close()

    return await asyncio.start_server(reply_garbage, "127.0.0.1", 0)


async def test_malformed_storage_response_does_not_leak_the_signed_url(
    session: aiohttp.ClientSession, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG, logger="aiotripsy")
    server = await _garbage_server()
    port = server.sockets[0].getsockname()[1]
    ticket = UploadTicket(upload_url=f"http://127.0.0.1:{port}/put?sig={SIGNATURE}")
    try:
        with pytest.raises(TripsyConnectionError, match="storage upload") as err:
            await async_upload_to_storage(session, ticket, b"data")
    finally:
        server.close()
        await server.wait_closed()

    assert SIGNATURE not in "".join(traceback.format_exception(err.value))
    assert all(SIGNATURE not in str(e) and SIGNATURE not in repr(e) for e in _chain(err.value))
    assert SIGNATURE not in caplog.text


STORAGE_URL = f"http://127.0.0.1:1/put?sig={SIGNATURE}"


@pytest.mark.parametrize(
    "error",
    [
        # What aiohttp raises when sock_connect expires.
        aiohttp.ConnectionTimeoutError(f"Connection timeout to host {URL(STORAGE_URL)}"),
        # What aiohttp raises when the connection drops while sending the body.
        aiohttp.ClientOSError(32, f"Can not write request body for {URL(STORAGE_URL)}"),
    ],
    ids=["connect timeout", "write failure"],
)
async def test_storage_network_errors_do_not_leak_the_signed_url(
    session: aiohttp.ClientSession, monkeypatch: pytest.MonkeyPatch, error: aiohttp.ClientError
) -> None:
    url = STORAGE_URL

    def failing_request(*args: Any, **kwargs: Any) -> Awaitable[aiohttp.ClientResponse]:
        async def fail() -> aiohttp.ClientResponse:
            raise error

        return fail()

    monkeypatch.setattr(session, "request", failing_request)

    with pytest.raises(TripsyConnectionError, match=type(error).__name__) as err:
        await async_upload_to_storage(session, UploadTicket(upload_url=url), b"data")

    assert SIGNATURE not in "".join(traceback.format_exception(err.value))
    assert all(SIGNATURE not in str(e) for e in _chain(err.value))
