"""OAuth 2 helpers for Tripsy's authorization server."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence

import aiohttp

from .const import DEFAULT_TIMEOUT, OAUTH_URL
from .exceptions import TripsyConnectionError, TripsyResponseError


async def async_register_client(
    session: aiohttp.ClientSession,
    *,
    client_name: str,
    redirect_uris: Sequence[str],
    host: str = OAUTH_URL,
    timeout: float = DEFAULT_TIMEOUT,
) -> str:
    """Register a public OAuth client and return its ``client_id``.

    Uses Tripsy's open dynamic client registration (RFC 7591). The client has no
    secret, so every authorization must use PKCE.
    """
    payload = {
        "client_name": client_name,
        "redirect_uris": list(redirect_uris),
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
    }
    try:
        async with asyncio.timeout(timeout):
            response = await session.post(
                f"{host.rstrip('/')}/o/register/",
                json=payload,
                headers={"Accept": "application/json"},
            )
            if response.status >= 500:
                raise TripsyConnectionError(f"Tripsy returned HTTP {response.status}")
            try:
                data = await response.json()
            except (aiohttp.ContentTypeError, ValueError) as err:
                raise TripsyResponseError(
                    "Registration response was not JSON", response.status
                ) from err
    except (TimeoutError, aiohttp.ClientError) as err:
        raise TripsyConnectionError("Could not reach Tripsy") from err

    if response.status >= 400:
        reason = data.get("error", "unknown_error") if isinstance(data, dict) else "unknown_error"
        raise TripsyResponseError(f"Client registration rejected: {reason}", response.status)

    client_id = data.get("client_id") if isinstance(data, dict) else None
    if not isinstance(client_id, str) or not client_id:
        raise TripsyResponseError("Registration response did not contain a client_id")
    return client_id
