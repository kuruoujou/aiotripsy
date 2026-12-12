"""Request plumbing shared by the client and the public helpers."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

import aiohttp

from .exceptions import (
    TripsyConnectionError,
    TripsyForbiddenError,
    TripsyNotFoundError,
    TripsyResponseError,
    TripsyValidationError,
)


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
    """Return parsed JSON, ``None`` for an empty body, or ``NonJson`` otherwise."""
    text = await response.text()
    if not text.strip():
        return None
    try:
        return json.loads(text)
    except ValueError:
        return NonJson(text)


def raise_for_status(status: int, body: Any, context: str) -> None:
    """Map 4xx and 5xx responses other than 401 to aiotripsy errors."""
    if status >= 500:
        raise TripsyConnectionError(f"Tripsy returned HTTP {status} for {context}")
    if status == 400:
        errors = body if isinstance(body, dict) else {}
        raise TripsyValidationError(f"Tripsy rejected {context}: {errors}", status, errors)
    if status == 403:
        raise TripsyForbiddenError(f"Not allowed: {context}", status)
    if status == 404:
        raise TripsyNotFoundError(f"Not found: {context}", status)
    if status >= 400:
        raise TripsyResponseError(f"Tripsy returned HTTP {status} for {context}", status)


def require_json(body: Any, status: int, context: str) -> Any:
    """Reject a successful response that was not JSON."""
    if isinstance(body, NonJson):
        raise TripsyResponseError(f"Tripsy returned a non-JSON response for {context}", status)
    return body


async def send(
    request: Awaitable[aiohttp.ClientResponse], timeout: float, context: str
) -> tuple[int, Any]:
    """Await a request and read its body, mapping network failures and timeouts."""
    try:
        async with asyncio.timeout(timeout):
            response = await request
            return response.status, await read_body(response)
    except (TimeoutError, aiohttp.ClientError) as err:
        raise TripsyConnectionError(f"Could not reach Tripsy ({context})") from err
