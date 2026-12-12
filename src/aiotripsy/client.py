"""Read-only client for the Tripsy public API."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

import aiohttp

from .auth import AbstractAuth
from .const import DEFAULT_MAX_PAGES, DEFAULT_TIMEOUT
from .exceptions import (
    TripsyAuthenticationError,
    TripsyConnectionError,
    TripsyResponseError,
)
from .models import Activity, Hosting, Transportation, Trip, User


def _format_since(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class TripsyClient:
    """Async client for reading a user's Tripsy itinerary.

    Lists use the read-only ``/v2`` routes, which paginate at 100 items and
    support ``updatedSince`` for incremental sync. Note that Tripsy subtracts two
    days from ``updatedSince`` server-side, so deltas overlap. Merge them by ``id``.
    """

    def __init__(
        self,
        auth: AbstractAuth,
        *,
        timeout: float = DEFAULT_TIMEOUT,
        max_pages: int = DEFAULT_MAX_PAGES,
    ) -> None:
        """Create a client using the given auth provider."""
        self.auth = auth
        self._timeout = timeout
        self._max_pages = max_pages

    async def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            async with asyncio.timeout(self._timeout):
                response = await self.auth.request(method, path, **kwargs)
                if response.status == 401:
                    raise TripsyAuthenticationError("Tripsy rejected the access token")
                if response.status >= 500:
                    raise TripsyConnectionError(f"Tripsy returned HTTP {response.status}")
                if response.status >= 400:
                    raise TripsyResponseError(
                        f"Tripsy returned HTTP {response.status} for {path}", response.status
                    )
                try:
                    return await response.json()
                except (aiohttp.ContentTypeError, ValueError) as err:
                    raise TripsyResponseError(
                        f"Tripsy returned a non-JSON response for {path}", response.status
                    ) from err
        except (TimeoutError, aiohttp.ClientError) as err:
            raise TripsyConnectionError(f"Could not reach Tripsy ({path})") from err

    async def _paginate(
        self,
        path: str,
        *,
        updated_since: datetime | None = None,
        deleted: bool = False,
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for page in range(1, self._max_pages + 1):
            params: dict[str, str] = {"page": str(page)}
            if deleted:
                params["deleted"] = "true"
            if updated_since is not None:
                params["updatedSince"] = _format_since(updated_since)
            data = await self._request("GET", path, params=params)
            if not isinstance(data, dict) or not isinstance(data.get("results"), list):
                raise TripsyResponseError(f"Unexpected list response shape for {path}")
            results.extend(item for item in data["results"] if isinstance(item, dict))
            if not data.get("next"):
                return results
        raise TripsyResponseError(f"{path} exceeded {self._max_pages} pages")

    async def _deleted_ids(self, path: str, updated_since: datetime | None) -> list[int]:
        items = await self._paginate(path, updated_since=updated_since, deleted=True)
        return [item["id"] for item in items if isinstance(item.get("id"), int)]

    async def async_get_me(self) -> User:
        """Return the authenticated user."""
        data = await self._request("GET", "/v1/me")
        if not isinstance(data, dict):
            raise TripsyResponseError("Unexpected /v1/me response shape")
        return User.from_dict(data)

    async def async_get_trips(self, updated_since: datetime | None = None) -> list[Trip]:
        """Return trips the user owns or collaborates on."""
        items = await self._paginate("/v2/trips", updated_since=updated_since)
        return [Trip.from_dict(item) for item in items]

    async def async_get_deleted_trip_ids(self, updated_since: datetime | None = None) -> list[int]:
        """Return IDs of trips deleted since ``updated_since``."""
        return await self._deleted_ids("/v2/trips", updated_since)

    async def async_get_transportations(
        self, trip_id: int, updated_since: datetime | None = None
    ) -> list[Transportation]:
        """Return a trip's flights, trains and other legs."""
        items = await self._paginate(
            f"/v2/trip/{trip_id}/transportations", updated_since=updated_since
        )
        return [Transportation.from_dict(item) for item in items]

    async def async_get_deleted_transportation_ids(
        self, trip_id: int, updated_since: datetime | None = None
    ) -> list[int]:
        """Return IDs of a trip's legs deleted since ``updated_since``."""
        return await self._deleted_ids(f"/v2/trip/{trip_id}/transportations", updated_since)

    async def async_get_hostings(
        self, trip_id: int, updated_since: datetime | None = None
    ) -> list[Hosting]:
        """Return a trip's stays."""
        items = await self._paginate(f"/v2/trip/{trip_id}/hostings", updated_since=updated_since)
        return [Hosting.from_dict(item) for item in items]

    async def async_get_deleted_hosting_ids(
        self, trip_id: int, updated_since: datetime | None = None
    ) -> list[int]:
        """Return IDs of a trip's stays deleted since ``updated_since``."""
        return await self._deleted_ids(f"/v2/trip/{trip_id}/hostings", updated_since)

    async def async_get_activities(
        self, trip_id: int, updated_since: datetime | None = None
    ) -> list[Activity]:
        """Return a trip's activities."""
        items = await self._paginate(f"/v2/trip/{trip_id}/activities", updated_since=updated_since)
        return [Activity.from_dict(item) for item in items]

    async def async_get_deleted_activity_ids(
        self, trip_id: int, updated_since: datetime | None = None
    ) -> list[int]:
        """Return IDs of a trip's activities deleted since ``updated_since``."""
        return await self._deleted_ids(f"/v2/trip/{trip_id}/activities", updated_since)
