"""OAuth 2 helpers for Tripsy's authorization server."""

from __future__ import annotations

from collections.abc import Sequence

import aiohttp

from ._http import raise_for_status, request, require_json
from .const import DEFAULT_TIMEOUT, OAUTH_URL
from .exceptions import TripsyResponseError

REGISTER_PATH = "/o/register/"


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
    secret, so every authorization must use PKCE. A rejected registration raises
    ``TripsyValidationError`` with the RFC 7591 ``error`` in its body.
    """
    payload = {
        "client_name": client_name,
        "redirect_uris": list(redirect_uris),
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
    }
    context = f"POST {REGISTER_PATH}"
    reply = await request(
        session,
        "POST",
        f"{host.rstrip('/')}{REGISTER_PATH}",
        json=payload,
        headers={"Accept": "application/json"},
        timeout=timeout,
        context=context,
    )
    raise_for_status(reply, context)
    data = require_json(reply.body, reply.status, context)
    client_id = data.get("client_id") if isinstance(data, dict) else None
    if not isinstance(client_id, str) or not client_id:
        raise TripsyResponseError(f"{context}: response has no client_id", reply.status, data)
    return client_id
