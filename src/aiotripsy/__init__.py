"""Async Python client for the Tripsy travel planner public API."""

from __future__ import annotations

from .auth import AbstractAuth, TokenAuth, async_login
from .client import TripsyClient
from .const import (
    API_URL,
    OAUTH_AUTHORIZE_URL,
    OAUTH_REGISTER_URL,
    OAUTH_TOKEN_URL,
    OAUTH_URL,
)
from .exceptions import (
    TripsyAuthenticationError,
    TripsyConnectionError,
    TripsyError,
    TripsyResponseError,
)
from .models import Activity, Hosting, Transportation, Trip, User
from .oauth import async_register_client

__all__ = [
    "API_URL",
    "OAUTH_AUTHORIZE_URL",
    "OAUTH_REGISTER_URL",
    "OAUTH_TOKEN_URL",
    "OAUTH_URL",
    "AbstractAuth",
    "Activity",
    "Hosting",
    "TokenAuth",
    "Transportation",
    "Trip",
    "TripsyAuthenticationError",
    "TripsyClient",
    "TripsyConnectionError",
    "TripsyError",
    "TripsyResponseError",
    "User",
    "async_login",
    "async_register_client",
]
