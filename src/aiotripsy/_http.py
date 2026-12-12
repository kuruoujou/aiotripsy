"""Request plumbing shared by the client and the public helpers."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime
from typing import Any, NamedTuple

import aiohttp
from mashumaro import DataClassDictMixin
from yarl import URL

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

# Largest response body read into memory. Tripsy's biggest replies are pages of
# 100 items and emails with their attachments inline.
MAX_RESPONSE_BYTES = 32 * 1024 * 1024

# Limits that apply only when a request has no total timeout: getting a
# connection (including waiting for a free one in the pool), opening the socket,
# and waiting for the next bytes of a response. aiohttp starts the read limit
# only after the request body is sent, so slow uploads are not cut short.
CONNECT_TIMEOUT = 60.0
SOCK_CONNECT_TIMEOUT = 30.0
SOCK_READ_TIMEOUT = 60.0

# Longest Retry-After honored; anything later is read as this.
MAX_RETRY_AFTER = 86400.0

_DIGITS = re.compile(r"[0-9]+")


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


async def _read_limited(response: aiohttp.ClientResponse, context: str, limit: int) -> bytes:
    """Read the whole body, refusing one larger than ``limit`` bytes."""
    chunks: list[bytes] = []
    size = 0
    async for chunk in response.content.iter_any():
        size += len(chunk)
        if size > limit:  # the caller's release() then drops the half-read connection
            raise TripsyResponseError(f"{context}: response is larger than {limit} bytes")
        chunks.append(chunk)
    return b"".join(chunks)


async def read_body(response: aiohttp.ClientResponse, context: str, limit: int) -> Any:
    """Return parsed JSON, ``None`` for an empty body, or ``NonJson`` otherwise.

    Decoding never fails: bytes that don't match the charset are replaced, so an
    odd proxy error page still reaches the status checks.
    """
    raw = await _read_limited(response, context, limit)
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
    """Return the seconds a ``Retry-After`` header asks for, or None if unusable.

    Never raises, and never returns more than ``MAX_RETRY_AFTER``, so the value is
    always safe to sleep on.
    """
    value = headers.get("Retry-After", "").strip()
    if _DIGITS.fullmatch(value):  # ASCII only: str.isdigit() accepts "²"
        return min(float(value), MAX_RETRY_AFTER)
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return min(max(0.0, (when - datetime.now(UTC)).total_seconds()), MAX_RETRY_AFTER)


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


def _failure(err: BaseException, redact: bool) -> str:
    """Name a network failure without quoting anything that may hold the URL."""
    kind = type(err).__name__
    # OS errors name the host and port, or the URL if sending a body failed.
    # Timeouts and response errors quote the URL. Callers redact URLs that are
    # credentials; the others hold nothing secret.
    if not redact and isinstance(err, aiohttp.ClientOSError):
        return f"{kind}: {err}"
    return kind


def _client_timeout(timeout: float | None) -> aiohttp.ClientTimeout:
    """Return aiohttp's per-request timeout, replacing the session's entirely."""
    if timeout is not None:
        # asyncio.timeout bounds everything; no shorter limit may undercut it.
        return aiohttp.ClientTimeout(total=None)
    return aiohttp.ClientTimeout(
        total=None,
        connect=CONNECT_TIMEOUT,
        sock_connect=SOCK_CONNECT_TIMEOUT,
        sock_read=SOCK_READ_TIMEOUT,
    )


async def request(
    session: aiohttp.ClientSession,
    method: str,
    url: str | URL,
    *,
    timeout: float | None,
    context: str,
    headers: Mapping[str, str] | None = None,
    params: Mapping[str, str] | None = None,
    json: Any = None,
    data: bytes | None = None,
    redact: bool = False,
    max_body: int | None = None,
) -> Reply:
    """Send one request and read its body, mapping network failures and timeouts.

    Every request goes through here: redirects are never followed, JSON bodies are
    encoded with :func:`encode`, and the body read is capped at ``max_body`` bytes
    (``MAX_RESPONSE_BYTES`` if None). ``timeout`` bounds the whole exchange and
    replaces the session's own timeout. None means no total limit, but getting a
    connection and waiting for response bytes stay bounded.
    ``redact`` keeps the URL and the underlying exception out of any error, for
    URLs that are credentials. Logs each outcome at DEBUG, never bodies or URLs.
    """
    start = time.monotonic()
    failure: str | None = None
    try:
        async with asyncio.timeout(timeout):
            response = await session.request(
                method,
                url,
                params=params,
                json=None if json is None else encode(json),
                data=data,
                headers=headers,
                allow_redirects=False,
                timeout=_client_timeout(timeout),
            )
            try:
                body = await read_body(
                    response, context, MAX_RESPONSE_BYTES if max_body is None else max_body
                )
            finally:
                response.release()
            reply = Reply(response.status, body, response.headers)
    except (TimeoutError, aiohttp.ClientError) as err:
        failure = _failure(err, redact)
        _LOGGER.debug("%s failed after %.2fs: %s", context, time.monotonic() - start, failure)
        if not redact:
            raise TripsyConnectionError(f"Could not reach Tripsy ({context}): {failure}") from err
    if failure is not None:
        # Raised outside the except block, so not even __context__ holds the URL.
        raise TripsyConnectionError(f"{context} failed: {failure}")
    _LOGGER.debug("%s -> HTTP %s in %.2fs", context, reply.status, time.monotonic() - start)
    return reply
