"""Request plumbing shared by the client and the public helpers."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime
from typing import Any, NamedTuple

import aiohttp
from mashumaro import DataClassDictMixin

from .exceptions import (
    TripsyAuthenticationError,
    TripsyConnectionError,
    TripsyForbiddenError,
    TripsyNotFoundError,
    TripsyRateLimitError,
    TripsyResponseError,
    TripsyValidationError,
)

_LOGGER = logging.getLogger("aiotripsy")

# Longest server-supplied text quoted in an exception message.
MAX_DETAIL = 200


class Reply(NamedTuple):
    """A response's status, parsed body and headers."""

    status: int
    body: Any
    headers: Mapping[str, str]


@dataclass(frozen=True)
class NonJson:
    """A successful response body that is not JSON, such as an HTML page."""

    text: str


def format_datetime(value: datetime) -> str:
    """Format as Tripsy's UTC ``YYYY-MM-DDTHH:MM:SSZ``; naive values are taken as UTC."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def encode(value: Any) -> Any:
    """Convert dates and datetimes inside a request body to Tripsy's formats."""
    if isinstance(value, datetime):
        return format_datetime(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {key: encode(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [encode(item) for item in value]
    return value


def check_id(value: object) -> int:
    """Return ``value`` if it is an integer ID, so it is safe to put in a path."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"Tripsy IDs must be integers, got {value!r}")
    return value


async def read_body(response: aiohttp.ClientResponse) -> Any:
    """Return parsed JSON, ``None`` for an empty body, or ``NonJson`` otherwise.

    Decoding never fails: bytes that don't match the charset are replaced, so an
    odd proxy error page still reaches the status checks.
    """
    raw = await response.read()
    try:
        text = raw.decode(response.charset or "utf-8", errors="replace")
    except LookupError:  # unknown charset name
        text = raw.decode("utf-8", errors="replace")
    if not text.strip():
        return None
    try:
        return json.loads(text)
    except (ValueError, RecursionError):  # RecursionError: absurdly deep nesting
        return NonJson(text)


def describe(body: Any) -> str:
    """Return a short, quoted excerpt of a response body for an error message."""
    if isinstance(body, dict) and isinstance(body.get("detail"), str):
        text = body["detail"]
    elif isinstance(body, NonJson):
        text = body.text
    elif body is None:
        return ""
    else:
        text = json.dumps(body)
    text = text.strip()
    if len(text) > MAX_DETAIL:
        text = text[:MAX_DETAIL] + "…"
    # repr() keeps server-controlled newlines and control characters out of logs.
    return f" ({text!r})" if text else ""


def _field_errors(body: Any) -> dict[str, Any]:
    if isinstance(body, dict):
        return body
    if isinstance(body, list):
        return {"non_field_errors": body}
    if isinstance(body, str):
        return {"non_field_errors": [body]}
    return {}


def retry_after(headers: Mapping[str, str]) -> float | None:
    """Return the seconds a ``Retry-After`` header asks for, or None."""
    value = headers.get("Retry-After", "").strip()
    if value.isdigit():
        return float(value)
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return max(0.0, (when - datetime.now(UTC)).total_seconds())


def raise_for_status(reply: Reply, context: str) -> None:
    """Map redirects and error statuses to aiotripsy errors.

    ``context`` names the request, such as ``"GET /v1/me"``. Redirects are never
    followed, so a 3xx here is unexpected and raises ``TripsyResponseError``.
    """
    status, body = reply.status, reply.body
    if status < 300:
        return
    message = f"{context}: HTTP {status}{describe(body)}"
    if status == 429:
        raise TripsyRateLimitError(message, status, retry_after(reply.headers))
    if status >= 500:
        raise TripsyConnectionError(message, status)
    if status == 400:
        raise TripsyValidationError(message, status, _field_errors(body), body)
    if status == 401:
        raise TripsyAuthenticationError(message, status, body)
    if status == 403:
        raise TripsyForbiddenError(message, status, body)
    if status == 404:
        raise TripsyNotFoundError(message, status, body)
    raise TripsyResponseError(message, status, body)


def require_json(body: Any, status: int, context: str) -> Any:
    """Reject a successful response that was not JSON."""
    if isinstance(body, NonJson):
        raise TripsyResponseError(f"{context}: expected JSON{describe(body)}", status)
    return body


def parse_model[M: DataClassDictMixin](model: type[M], data: Any, context: str) -> M:
    """Build a model from a response object, or raise ``TripsyResponseError``."""
    if not isinstance(data, dict):
        raise TripsyResponseError(f"{context}: unexpected response shape", body=data)
    try:
        return model.from_dict(data)
    except (ValueError, LookupError, TypeError) as err:  # mashumaro's parse errors
        raise TripsyResponseError(f"{context}: could not parse response ({err})") from err


async def send(
    request: Awaitable[aiohttp.ClientResponse], timeout: float | None, context: str
) -> Reply:
    """Await a request and read its body, mapping network failures and timeouts.

    ``timeout`` covers sending the request and reading the whole response; None
    means no limit. Logs each request's outcome at DEBUG, never its body.
    """
    start = time.monotonic()
    try:
        async with asyncio.timeout(timeout):
            response = await request
            reply = Reply(response.status, await read_body(response), response.headers)
    except (TimeoutError, aiohttp.ClientError) as err:
        _LOGGER.debug(
            "%s failed after %.2fs: %s", context, time.monotonic() - start, type(err).__name__
        )
        raise TripsyConnectionError(f"Could not reach Tripsy ({context})") from err
    _LOGGER.debug("%s -> HTTP %s in %.2fs", context, reply.status, time.monotonic() - start)
    return reply
