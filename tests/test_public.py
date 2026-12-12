"""Routes that work without signing in, plus the alternative-email error quirk."""

from __future__ import annotations

import logging
from collections.abc import Awaitable
from typing import Any

import aiohttp
import pytest

from aiotripsy import (
    TokenAuth,
    TripsyClient,
    TripsyConnectionError,
    TripsyResponseError,
    TripsyValidationError,
    UploadTicket,
    User,
    async_confirm_password_reset,
    async_prepare_public_upload,
    async_request_password_reset,
    async_signup,
    async_verify_email,
)

from .conftest import FakeTripsy
from .payloads import PROFILE, PUBLIC_UPLOAD


async def test_signup_returns_the_new_profile(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    fake.add("POST", "/v1/signup", status=201, json_body=PROFILE)

    user = await async_signup(
        session, "new@example.com", "s3cret-pass", name="New User", host=fake.url
    )

    assert isinstance(user, User)
    assert fake.requests[0].json == {
        "username": "new@example.com",
        "password": "s3cret-pass",
        "name": "New User",
    }
    assert "Authorization" not in fake.requests[0].headers


async def test_signup_with_taken_username_raises_validation_error(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    errors = {"username": ["A user with this username already exists."]}
    fake.add("POST", "/v1/signup", status=400, json_body=errors)

    with pytest.raises(TripsyValidationError) as err:
        await async_signup(session, "taken@example.com", "pw", host=fake.url)

    assert err.value.errors == errors


async def test_request_password_reset(session: aiohttp.ClientSession, fake: FakeTripsy) -> None:
    fake.add("POST", "/auth/password/reset/", json_body={"detail": "sent"})

    await async_request_password_reset(session, "test@example.com", host=fake.url)

    assert fake.requests[0].json == {"email": "test@example.com"}


async def test_confirm_password_reset_sends_password_twice(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    fake.add("POST", "/auth/password/reset/confirm/", json_body={"detail": "done"})

    await async_confirm_password_reset(session, "MQ", "tok-1", "n3w-pass", host=fake.url)

    assert fake.requests[0].json == {
        "uid": "MQ",
        "token": "tok-1",
        "new_password1": "n3w-pass",
        "new_password2": "n3w-pass",
    }


async def test_verify_email_accepts_the_html_confirmation(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    fake.add(
        "GET", "/v1/emails/abc123/verify", text="<html>Verified</html>", content_type="text/html"
    )

    await async_verify_email(session, "abc123", host=fake.url)

    assert fake.requests[0].path == "/v1/emails/abc123/verify"


async def test_verify_email_with_bad_hash_raises_validation_error(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    fake.add(
        "GET",
        "/v1/emails/nope/verify",
        status=401,
        text="<html>Invalid</html>",
        content_type="text/html",
    )

    with pytest.raises(TripsyValidationError):
        await async_verify_email(session, "nope", host=fake.url)


async def test_public_routes_map_outages_to_connection_errors(
    session: aiohttp.ClientSession,
) -> None:
    with pytest.raises(TripsyConnectionError):
        await async_request_password_reset(session, "a@example.com", host="http://127.0.0.1:1")


async def test_prepare_public_upload_needs_no_token(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    fake.add("POST", "/v1/storage/uploads", json_body=PUBLIC_UPLOAD)

    ticket = await async_prepare_public_upload(
        session,
        purpose="profile_photo",
        filename="avatar.jpg",
        content_type="image/jpeg",
        host=fake.url,
    )

    assert isinstance(ticket, UploadTicket)
    assert ticket.public_url == PUBLIC_UPLOAD["public_url"]
    assert ticket.headers["x-amz-acl"] == "public-read"
    assert "Authorization" not in fake.requests[0].headers


@pytest.mark.parametrize("reason", ["invalid_email", "invalid_already_registered"])
async def test_add_email_rejection_is_a_validation_error_not_a_sign_in_failure(
    session: aiohttp.ClientSession, fake: FakeTripsy, reason: str
) -> None:
    # Tripsy answers a bad address with 401, which normally means a bad token.
    fake.add("POST", "/v1/emails/add", status=401, json_body={"success": False, "error": reason})
    client = TripsyClient(TokenAuth(session, "t", host=fake.url))

    with pytest.raises(TripsyValidationError, match=reason):
        await client.async_add_email("bad")


async def test_public_trip_cover_upload_names_its_trip(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    fake.add("POST", "/v1/storage/uploads", json_body={**PUBLIC_UPLOAD, "purpose": "trip_cover"})

    await async_prepare_public_upload(
        session,
        purpose="trip_cover",
        filename="cover.jpg",
        content_type="image/jpeg",
        content_length=2048,
        trip_id=42,
        host=fake.url,
    )

    assert fake.requests[0].json == {
        "purpose": "trip_cover",
        "filename": "cover.jpg",
        "content_type": "image/jpeg",
        "content_length": 2048,
        "parent_type": "trip",
        "parent_id": 42,
    }


async def test_signup_with_unexpected_response_raises(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    fake.add("POST", "/v1/signup", status=201, json_body=["not", "a", "profile"])

    with pytest.raises(TripsyResponseError):
        await async_signup(session, "a@example.com", "pw", host=fake.url)


async def test_verification_hash_stays_out_of_logs_and_errors(
    session: aiohttp.ClientSession, fake: FakeTripsy, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG, logger="aiotripsy")
    fake.add("GET", "/v1/emails/SECRETHASH/verify", status=404, json_body={"detail": "x"})

    with pytest.raises(TripsyResponseError) as err:
        await async_verify_email(session, "SECRETHASH", host=fake.url)

    assert "SECRETHASH" not in str(err.value)
    assert "SECRETHASH" not in caplog.text


async def test_unreachable_verification_does_not_leak_the_hash(
    session: aiohttp.ClientSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    def timeout(*args: Any, **kwargs: Any) -> Awaitable[aiohttp.ClientResponse]:
        async def fail() -> aiohttp.ClientResponse:
            raise aiohttp.ConnectionTimeoutError(f"Connection timeout to host {args[1]}")

        return fail()

    monkeypatch.setattr(session, "request", timeout)

    with pytest.raises(TripsyConnectionError) as err:
        await async_verify_email(session, "SECRETHASH", host="http://127.0.0.1:1")

    assert "SECRETHASH" not in str(err.value)
    assert err.value.__cause__ is None
    assert err.value.__context__ is None
