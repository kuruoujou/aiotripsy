"""Calls that work without signing in, and uploading bytes to storage."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

import aiohttp
from yarl import URL

from ._http import check_id, describe, parse_model, raise_for_status, request, require_json
from .const import API_URL, DEFAULT_TIMEOUT, DEFAULT_UPLOAD_TIMEOUT
from .exceptions import (
    TripsyAuthenticationError,
    TripsyConnectionError,
    TripsyForbiddenError,
    TripsyResponseError,
    TripsyValidationError,
)
from .models import UploadTicket, User


async def _public_request(
    session: aiohttp.ClientSession,
    method: str,
    host: str,
    path: str,
    *,
    json: Any = None,
    timeout: float,
    expect_json: bool = True,
    context: str | None = None,
    redact: bool = False,
) -> Any:
    context = context or f"{method} {path}"
    reply = await request(
        session,
        method,
        f"{host.rstrip('/')}{path}",
        json=json,
        headers={"Accept": "application/json"},
        timeout=timeout,
        context=context,
        redact=redact,
    )
    raise_for_status(reply, context)
    return require_json(reply.body, reply.status, context) if expect_json else None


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
    body = {"username": username, "password": password}
    try:
        data = await _public_request(session, "POST", host, "/auth", json=body, timeout=timeout)
    except (TripsyValidationError, TripsyForbiddenError) as err:
        # Tripsy answers wrong credentials with 400; 403 is a blocked account.
        raise TripsyAuthenticationError(
            f"Tripsy rejected the credentials (HTTP {err.status})", err.status, err.body
        ) from err
    token = data.get("token") if isinstance(data, dict) else None
    if not isinstance(token, str) or not token:
        raise TripsyResponseError("Login response did not contain a token")
    return token


async def async_signup(
    session: aiohttp.ClientSession,
    username: str,
    password: str,
    *,
    email: str | None = None,
    name: str | None = None,
    photo_url: str | None = None,
    host: str = API_URL,
    timeout: float = DEFAULT_TIMEOUT,
) -> User:
    """Create a Tripsy account. ``email`` defaults to ``username``.

    Raises ``TripsyValidationError`` if the username or email is taken.
    """
    body = {"username": username, "password": password}
    optional = {"email": email, "name": name, "photo_url": photo_url}
    body.update({key: value for key, value in optional.items() if value is not None})
    data = await _public_request(session, "POST", host, "/v1/signup", json=body, timeout=timeout)
    return parse_model(User, data, "/v1/signup")


async def async_request_password_reset(
    session: aiohttp.ClientSession,
    email: str,
    *,
    host: str = API_URL,
    timeout: float = DEFAULT_TIMEOUT,
) -> None:
    """Ask Tripsy to email a password-reset link."""
    await _public_request(
        session, "POST", host, "/auth/password/reset/", json={"email": email}, timeout=timeout
    )


async def async_confirm_password_reset(
    session: aiohttp.ClientSession,
    uid: str,
    token: str,
    new_password: str,
    *,
    host: str = API_URL,
    timeout: float = DEFAULT_TIMEOUT,
) -> None:
    """Set a new password using the ``uid`` and ``token`` from the reset email."""
    body = {
        "uid": uid,
        "token": token,
        "new_password1": new_password,
        "new_password2": new_password,
    }
    await _public_request(
        session, "POST", host, "/auth/password/reset/confirm/", json=body, timeout=timeout
    )


async def async_verify_email(
    session: aiohttp.ClientSession,
    verification_hash: str,
    *,
    host: str = API_URL,
    timeout: float = DEFAULT_TIMEOUT,
) -> None:
    """Confirm an extra email address with the hash from its verification link.

    Raises ``TripsyValidationError`` if the hash is invalid.
    """
    path = f"/v1/emails/{quote(verification_hash, safe='')}/verify"
    # The hash proves ownership of the address, so it stays out of logs and errors.
    try:
        await _public_request(
            session,
            "GET",
            host,
            path,
            timeout=timeout,
            expect_json=False,
            context="GET /v1/emails/…/verify",
            redact=True,
        )
    except TripsyAuthenticationError as err:
        raise TripsyValidationError(
            "Invalid email verification link", err.status, body=err.body
        ) from err


async def async_prepare_public_upload(
    session: aiohttp.ClientSession,
    *,
    purpose: str,
    filename: str,
    content_type: str,
    content_length: int | None = None,
    trip_id: int | None = None,
    host: str = API_URL,
    timeout: float = DEFAULT_TIMEOUT,
) -> UploadTicket:
    """Get an upload URL for a profile photo or trip cover without signing in.

    ``purpose`` is ``profile_photo`` or ``trip_cover``. Save the ticket's
    ``public_url`` as ``photo_url`` or ``cover_image_url`` afterwards.
    """
    body: dict[str, Any] = {"purpose": purpose, "filename": filename, "content_type": content_type}
    if content_length is not None:
        body["content_length"] = content_length
    if trip_id is not None:
        body.update({"parent_type": "trip", "parent_id": check_id(trip_id)})
    data = await _public_request(
        session, "POST", host, "/v1/storage/uploads", json=body, timeout=timeout
    )
    return parse_model(UploadTicket, data, "/v1/storage/uploads")


_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def _storage_url(value: str) -> URL:
    """Parse an upload URL, refusing anything but HTTPS or HTTP to this machine.

    Uploads are often passports and tickets, so they never cross a network in the
    clear. The URL is a credential, so it stays out of the error and its traceback.
    """
    try:
        url = URL(value)
    except (TypeError, ValueError):
        url = None
    if url is None or not (
        (url.scheme == "https" and url.host)
        or (url.scheme == "http" and url.host in _LOOPBACK_HOSTS)
    ):
        raise TripsyResponseError("Storage upload ticket has an unusable upload URL")
    return url


async def async_upload_to_storage(
    session: aiohttp.ClientSession,
    ticket: UploadTicket,
    data: bytes,
    *,
    timeout: float | None = DEFAULT_UPLOAD_TIMEOUT,
) -> None:
    """Send file bytes to the ticket's storage URL with exactly its headers.

    No Tripsy credentials are sent: the URL itself authorizes the upload.
    Redirects are not followed, so the bytes only go where the ticket says.
    Failures raise ``TripsyConnectionError`` (5xx or network) or a plain
    ``TripsyResponseError``, never Tripsy's permission or validation errors.
    """
    method = ticket.method.upper()
    if method not in ("PUT", "POST"):
        raise TripsyResponseError(f"Storage upload ticket has unsupported method {method!r}")
    url = _storage_url(ticket.upload_url)
    status, body, _ = await request(
        session,
        method,
        url,
        data=data,
        headers=ticket.headers,
        timeout=timeout,
        context="storage upload",
        redact=True,
    )
    if status >= 500:
        raise TripsyConnectionError(f"storage upload: HTTP {status}{describe(body)}", status)
    if status >= 300:
        raise TripsyResponseError(f"storage upload: HTTP {status}{describe(body)}", status, body)
