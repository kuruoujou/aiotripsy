"""Authentication for the Tripsy public API."""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from typing import Any

import aiohttp

from .const import API_URL, DEFAULT_TIMEOUT
from .exceptions import (
    TripsyAuthenticationError,
    TripsyConnectionError,
    TripsyResponseError,
)


class AbstractAuth(ABC):
    """Supplies an access token for each request.

    Subclass this to plug in a token source, such as an OAuth 2 session that
    refreshes itself. OAuth access tokens use the ``Bearer`` scheme.
    """

    token_scheme = "Bearer"

    def __init__(self, session: aiohttp.ClientSession, host: str = API_URL) -> None:
        """Create the auth helper around an existing aiohttp session."""
        self.session = session
        self.host = host.rstrip("/")

    @abstractmethod
    async def async_get_access_token(self) -> str:
        """Return a valid access token."""

    async def request(self, method: str, path: str, **kwargs: Any) -> aiohttp.ClientResponse:
        """Make an authenticated request. ``path`` is relative to the API host."""
        token = await self.async_get_access_token()
        headers = dict(kwargs.pop("headers", None) or {})
        headers["Authorization"] = f"{self.token_scheme} {token}"
        headers.setdefault("Accept", "application/json")
        return await self.session.request(method, f"{self.host}{path}", headers=headers, **kwargs)


class TokenAuth(AbstractAuth):
    """Authenticate with a long-lived Tripsy API token."""

    token_scheme = "Token"

    def __init__(self, session: aiohttp.ClientSession, token: str, host: str = API_URL) -> None:
        """Create token auth from a token returned by :func:`async_login`."""
        super().__init__(session, host)
        self._token = token

    async def async_get_access_token(self) -> str:
        """Return the stored token."""
        return self._token


async def async_login(
    session: aiohttp.ClientSession,
    username: str,
    password: str,
    *,
    host: str = API_URL,
    timeout: float = DEFAULT_TIMEOUT,
) -> str:
    """Exchange an email or username and password for a Tripsy API token.

    The password is sent once and not kept. Store the returned token instead.
    """
    try:
        async with asyncio.timeout(timeout):
            response = await session.post(
                f"{host.rstrip('/')}/auth",
                json={"username": username, "password": password},
                headers={"Accept": "application/json"},
            )
            if response.status in (400, 401, 403):
                raise TripsyAuthenticationError("Tripsy rejected the credentials")
            if response.status >= 500:
                raise TripsyConnectionError(f"Tripsy returned HTTP {response.status}")
            if response.status >= 400:
                raise TripsyResponseError(
                    f"Unexpected HTTP {response.status} from login", response.status
                )
            try:
                data = await response.json()
            except (aiohttp.ContentTypeError, ValueError) as err:
                raise TripsyResponseError("Login response was not JSON") from err
    except (TimeoutError, aiohttp.ClientError) as err:
        raise TripsyConnectionError("Could not reach Tripsy") from err

    token = data.get("token") if isinstance(data, dict) else None
    if not isinstance(token, str) or not token:
        raise TripsyResponseError("Login response did not contain a token")
    return token
