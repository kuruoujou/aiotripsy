"""Promises that hold for every call: ID checks, token errors, redirects, rate limits."""

from __future__ import annotations

import inspect
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime as http_date
from typing import Any

import aiohttp
import pytest
from multidict import CIMultiDict, CIMultiDictProxy
from yarl import URL

from aiotripsy import (
    AbstractAuth,
    TripsyAuthenticationError,
    TripsyClient,
    TripsyConnectionError,
    TripsyRateLimitError,
    TripsyResponseError,
    TripsyValidationError,
    async_login,
    async_prepare_public_upload,
    async_verify_email,
)

from . import payloads
from .conftest import FakeTripsy

# Values for every required argument that is not an ID. A new method with a new
# argument name fails test_every_id_argument_is_checked_before_any_request until
# it is added here.
FILLERS: dict[str, Any] = {
    "fields": {},
    "permissions": {},
    "data": b"x",
    "filename": "f.pdf",
    "content_type": "application/pdf",
    "title": "T",
    "email": "a@example.com",
    "new_password": "pw",
    "purpose": "document",
}


def _id_cases() -> list[tuple[str, str]]:
    cases: list[tuple[str, str]] = []
    for name, method in inspect.getmembers(TripsyClient, inspect.iscoroutinefunction):
        if not name.startswith("async_"):
            continue
        cases.extend(
            (name, param) for param in inspect.signature(method).parameters if param.endswith("_id")
        )
    return cases


ID_CASES = _id_cases()


def test_id_cases_cover_the_whole_client() -> None:
    # Guards the parametrization below against silently finding nothing.
    assert len(ID_CASES) > 100
    assert ("async_upload_document", "trip_id") in ID_CASES


@pytest.mark.parametrize(("method_name", "bad_param"), ID_CASES)
async def test_every_id_argument_is_checked_before_any_request(
    client: TripsyClient, fake: FakeTripsy, method_name: str, bad_param: str
) -> None:
    method = getattr(client, method_name)
    kwargs: dict[str, Any] = {}
    for param in inspect.signature(method).parameters.values():
        if param.name == bad_param:
            kwargs[param.name] = "7"
        elif param.default is not inspect.Parameter.empty:
            continue
        elif param.name.endswith("_id"):
            kwargs[param.name] = 1
        elif param.name in FILLERS:
            kwargs[param.name] = FILLERS[param.name]
        else:
            pytest.fail(f"add a filler for {method_name}({param.name}=...)")

    with pytest.raises(ValueError, match="integer"):
        await method(**kwargs)

    assert fake.requests == []


async def test_public_upload_checks_its_trip_id_first(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    with pytest.raises(ValueError, match="integer"):
        await async_prepare_public_upload(
            session,
            purpose="trip_cover",
            filename="c.jpg",
            content_type="image/jpeg",
            trip_id="7",  # type: ignore[arg-type]
            host=fake.url,
        )

    assert fake.requests == []


# --- token provider failures -----------------------------------------------------------


class FailingAuth(AbstractAuth):
    def __init__(self, session: aiohttp.ClientSession, host: str, error: Exception) -> None:
        super().__init__(session, host)
        self.error = error

    async def async_get_access_token(self) -> str:
        raise self.error


async def test_token_refresh_failure_is_not_reported_as_a_connection_error(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    # What Home Assistant's OAuth2Session raises for a revoked refresh token.
    revoked = aiohttp.ClientResponseError(
        request_info=aiohttp.RequestInfo(
            URL("https://my.tripsy.app/o/token/"),
            "POST",
            CIMultiDictProxy(CIMultiDict()),
            URL("https://my.tripsy.app/o/token/"),
        ),
        history=(),
        status=400,
        message="invalid_grant",
    )
    client = TripsyClient(FailingAuth(session, fake.url, revoked))

    with pytest.raises(aiohttp.ClientResponseError) as err:
        await client.async_get_me()

    assert err.value is revoked
    assert fake.requests == []


async def test_token_provider_can_raise_tripsy_errors_itself(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    error = TripsyAuthenticationError("refresh token revoked")
    client = TripsyClient(FailingAuth(session, fake.url, error))

    with pytest.raises(TripsyAuthenticationError) as err:
        await client.async_get_trips()

    assert err.value is error


# --- 401 handling in one place ----------------------------------------------------------


async def test_unauthorized_error_keeps_status_and_body(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    fake.add("GET", "/v1/me", status=401, json_body={"detail": "Invalid token."})

    with pytest.raises(TripsyAuthenticationError, match="Invalid token") as err:
        await client.async_get_me()

    assert err.value.status == 401
    assert err.value.body == {"detail": "Invalid token."}


async def test_add_email_401_without_the_rejection_shape_is_a_sign_in_failure(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    fake.add("POST", "/v1/emails/add", status=401, json_body={"detail": "Invalid token."})

    with pytest.raises(TripsyAuthenticationError):
        await client.async_add_email("a@example.com")


# --- rate limiting ----------------------------------------------------------------------


async def test_rate_limit_is_its_own_transient_error(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    fake.add(
        "GET",
        "/v1/me",
        status=429,
        json_body={"detail": "Request was throttled."},
        headers={"Retry-After": "30"},
    )

    with pytest.raises(TripsyRateLimitError, match="throttled") as err:
        await client.async_get_me()

    assert isinstance(err.value, TripsyConnectionError)
    assert err.value.status == 429
    assert err.value.retry_after == 30


async def test_rate_limit_reads_an_http_date_retry_after(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    later = datetime.now(UTC) + timedelta(seconds=120)
    fake.add("GET", "/v1/me", status=429, text="", headers={"Retry-After": http_date(later, True)})

    with pytest.raises(TripsyRateLimitError) as err:
        await client.async_get_me()

    assert err.value.retry_after is not None
    assert 100 < err.value.retry_after <= 120


async def test_rate_limit_reads_a_retry_after_date_without_a_zone(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    # "-0000" means UTC with no zone information; parsedate gives a naive datetime.
    later = datetime.now(UTC) + timedelta(seconds=120)
    header = later.strftime("%a, %d %b %Y %H:%M:%S -0000")
    fake.add("GET", "/v1/me", status=429, text="", headers={"Retry-After": header})

    with pytest.raises(TripsyRateLimitError) as err:
        await client.async_get_me()

    assert err.value.retry_after is not None
    assert 100 < err.value.retry_after <= 120


@pytest.mark.parametrize("header", [None, "soon", "-5"])
async def test_rate_limit_without_a_usable_retry_after(
    client: TripsyClient, fake: FakeTripsy, header: str | None
) -> None:
    fake.add(
        "GET",
        "/v1/me",
        status=429,
        text="",
        headers={"Retry-After": header} if header is not None else None,
    )

    with pytest.raises(TripsyRateLimitError) as err:
        await client.async_get_me()

    assert err.value.retry_after is None


async def test_public_routes_report_rate_limits_too(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    fake.add("POST", "/auth", status=429, text="", headers={"Retry-After": "5"})

    with pytest.raises(TripsyRateLimitError):
        await async_login(session, "a", "b", host=fake.url)


# --- redirects --------------------------------------------------------------------------

Call = Callable[[TripsyClient, aiohttp.ClientSession, str], Awaitable[object]]


@pytest.mark.parametrize(
    ("method", "path", "call"),
    [
        ("GET", "/v1/me", lambda c, s, h: c.async_get_me()),
        ("POST", "/auth/password/change/", lambda c, s, h: c.async_change_password("pw")),
        ("POST", "/auth", lambda c, s, h: async_login(s, "a", "pw", host=h)),
    ],
    ids=["read", "password change", "login"],
)
async def test_redirects_are_not_followed(
    client: TripsyClient,
    session: aiohttp.ClientSession,
    fake: FakeTripsy,
    method: str,
    path: str,
    call: Call,
) -> None:
    fake.add(method, path, status=307, text="", headers={"Location": f"{fake.url}/elsewhere"})

    with pytest.raises(TripsyResponseError, match="307") as err:
        await call(client, session, fake.url)

    assert not isinstance(err.value, TripsyValidationError)
    assert [r.path for r in fake.requests] == [path]


# --- logging ----------------------------------------------------------------------------


async def test_requests_are_logged_at_debug_without_secrets(
    client: TripsyClient, fake: FakeTripsy, caplog: pytest.LogCaptureFixture
) -> None:
    fake.add("GET", "/v1/me", json_body=payloads.PROFILE)
    caplog.set_level(logging.DEBUG, logger="aiotripsy")

    await client.async_get_me()

    assert "GET /v1/me" in caplog.text
    assert "200" in caplog.text
    assert "secret-token" not in caplog.text
    assert "test@example.com" not in caplog.text


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("²", None),  # a non-ASCII digit
        ("x, 1 Jan 99999999999 00:00:00 GMT", None),  # a year too large for datetime
        ("9" * 400, 86400),  # would be float("inf")
        ("999999", 86400),
        ("Fri, 31 Dec 9999 23:59:59 GMT", 86400),
        ("86400", 86400),
    ],
    ids=["superscript", "huge year", "huge number", "over a day", "far future", "one day"],
)
async def test_retry_after_never_escapes_or_runs_away(
    client: TripsyClient, fake: FakeTripsy, header: str, expected: float | None
) -> None:
    fake.add("GET", "/v1/me", status=429, text="", headers={"Retry-After": header})

    with pytest.raises(TripsyRateLimitError) as err:
        await client.async_get_me()

    assert err.value.retry_after == expected


# --- translated errors keep the response ------------------------------------------------


@pytest.mark.parametrize("status", [400, 403])
async def test_rejected_login_keeps_status_and_body(
    session: aiohttp.ClientSession, fake: FakeTripsy, status: int
) -> None:
    body = {"non_field_errors": ["Unable to log in with provided credentials."]}
    fake.add("POST", "/auth", status=status, json_body=body)

    with pytest.raises(TripsyAuthenticationError) as err:
        await async_login(session, "a", "pw", host=fake.url)

    assert err.value.status == status
    assert err.value.body == body


async def test_bad_verification_link_keeps_status_and_body(
    session: aiohttp.ClientSession, fake: FakeTripsy
) -> None:
    fake.add("GET", "/v1/emails/abc/verify", status=401, json_body={"success": False})

    with pytest.raises(TripsyValidationError) as err:
        await async_verify_email(session, "abc", host=fake.url)

    assert err.value.status == 401
    assert err.value.body == {"success": False}


async def test_rejected_email_has_field_shaped_errors(
    client: TripsyClient, fake: FakeTripsy
) -> None:
    body = {"success": False, "error": "invalid_email"}
    fake.add("POST", "/v1/emails/add", status=401, json_body=body)

    with pytest.raises(TripsyValidationError) as err:
        await client.async_add_email("nope")

    assert err.value.errors == {"email": ["invalid_email"]}
    assert err.value.body == body
    assert err.value.status == 401
