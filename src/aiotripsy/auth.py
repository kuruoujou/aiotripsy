"""Authentication for the Tripsy public API."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

import aiohttp

from .const import API_URL


class AbstractAuth(ABC):
    """Supplies an access token for each request.

    Subclass this to plug in a token source, such as an OAuth 2 session that
    refreshes itself. OAuth access tokens use the ``Bearer`` scheme.

    ``session`` is public: the client also uses it, without credentials, to
    upload file bytes to storage.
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
