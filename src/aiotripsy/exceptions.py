"""Exceptions raised by aiotripsy."""

from __future__ import annotations

from typing import Any


class TripsyError(Exception):
    """Base class for all aiotripsy errors."""


class TripsyConnectionError(TripsyError):
    """Tripsy could not be reached, timed out, or returned a server error (5xx).

    These are usually transient; callers should retry later.
    """


class TripsyAuthenticationError(TripsyError):
    """The credentials or token were rejected."""


class TripsyResponseError(TripsyError):
    """Tripsy returned an unexpected client error or an unparseable response."""

    def __init__(self, message: str, status: int | None = None) -> None:
        """Store the HTTP status alongside the message."""
        super().__init__(message)
        self.status = status


class TripsyValidationError(TripsyResponseError):
    """Tripsy rejected the request's data (usually HTTP 400).

    ``errors`` holds Tripsy's error body, typically field names mapped to messages.
    """

    def __init__(
        self, message: str, status: int | None = None, errors: dict[str, Any] | None = None
    ) -> None:
        """Store the error body alongside the message and status."""
        super().__init__(message, status)
        self.errors: dict[str, Any] = errors or {}


class TripsyForbiddenError(TripsyResponseError):
    """The caller is signed in but may not access or change this object (HTTP 403).

    For documents and booking emails, this also covers a trip owner without an
    active Tripsy Pro subscription.
    """


class TripsyNotFoundError(TripsyResponseError):
    """The object doesn't exist or doesn't belong to the caller (HTTP 404)."""
