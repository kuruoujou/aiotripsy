"""Exceptions raised by aiotripsy."""

from __future__ import annotations

from typing import Any


class TripsyError(Exception):
    """Base class for all aiotripsy errors."""


class TripsyConnectionError(TripsyError):
    """Tripsy could not be reached, timed out, or returned a server error (5xx).

    These are usually transient; callers should retry later. ``status`` is set
    for server errors and None for network failures and timeouts.
    """

    def __init__(self, message: str, status: int | None = None) -> None:
        """Store the HTTP status, if there was one."""
        super().__init__(message)
        self.status = status


class TripsyRateLimitError(TripsyConnectionError):
    """Tripsy is throttling requests (HTTP 429).

    ``retry_after`` is the number of seconds Tripsy asked callers to wait, or
    None if it didn't say.
    """

    def __init__(self, message: str, status: int = 429, retry_after: float | None = None) -> None:
        """Store how long to wait before retrying."""
        super().__init__(message, status)
        self.retry_after = retry_after


class TripsyDuplicateError(TripsyError):
    """Tripsy already has this object, so it created nothing.

    Raised when a create reuses an ``internal_identifier`` (or, for categories, a
    slug): Tripsy answers with an empty success response instead of the object.
    """


class TripsyAuthenticationError(TripsyError):
    """The credentials or token were rejected.

    ``status`` and ``body`` are set when Tripsy answered with an error status.
    """

    def __init__(self, message: str, status: int | None = None, body: Any = None) -> None:
        """Store the HTTP status and response body, if there were any."""
        super().__init__(message)
        self.status = status
        self.body = body


class TripsyResponseError(TripsyError):
    """Tripsy returned an error or a response aiotripsy could not understand.

    ``body`` holds the parsed response body when there was one, such as
    ``{"detail": "..."}``. Treat it as untrusted server data.
    """

    def __init__(self, message: str, status: int | None = None, body: Any = None) -> None:
        """Store the HTTP status and response body alongside the message."""
        super().__init__(message)
        self.status = status
        self.body = body


class TripsyValidationError(TripsyResponseError):
    """Tripsy rejected the request's data (usually HTTP 400).

    ``errors`` holds Tripsy's error body, typically field names mapped to messages.
    """

    def __init__(
        self,
        message: str,
        status: int | None = None,
        errors: dict[str, Any] | None = None,
        body: Any = None,
    ) -> None:
        """Store the field errors alongside the message, status and raw body."""
        super().__init__(message, status, body)
        self.errors: dict[str, Any] = errors or {}


class TripsyForbiddenError(TripsyResponseError):
    """The caller is signed in but may not access or change this object (HTTP 403).

    For documents and booking emails, this also covers a trip owner without an
    active Tripsy Pro subscription.
    """


class TripsyNotFoundError(TripsyResponseError):
    """The object doesn't exist or doesn't belong to the caller (HTTP 404)."""
