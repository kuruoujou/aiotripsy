"""Exceptions raised by aiotripsy."""

from __future__ import annotations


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
