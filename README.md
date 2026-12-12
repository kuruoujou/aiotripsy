# aiotripsy

Async Python client for the [Tripsy](https://tripsy.app) public API. It covers every documented route: trips, flights and other legs, stays, activities, expenses, collaborators and guests, custom categories, documents and uploads, booking emails, the email inbox, and account management.

> Unofficial. Not affiliated with or endorsed by Tripsy.

## Install

```bash
pip install aiotripsy
```

## Usage

```python
import aiohttp
from aiotripsy import TokenAuth, TripsyClient, async_login

async with aiohttp.ClientSession() as session:
    token = await async_login(session, "you@example.com", "password")  # store the token
    client = TripsyClient(TokenAuth(session, token))

    for trip in await client.async_get_trips():
        print(trip.name, trip.dates)
        for leg in await client.async_get_transportations(trip.id, transportation_type="airplane"):
            print(" ", leg.transport_number, leg.departure_local, leg.departure_gate)
```

### Writing

Create and update methods take a dict of the fields to set. Each resource has a `TypedDict` of its writable fields (`TripFields`, `ActivityFields` and so on) so editors and type checkers can help. `date` and `datetime` values are converted for you, and naive datetimes are treated as UTC.

```python
from datetime import date, datetime, UTC

trip = await client.async_create_trip(
    {"name": "Italy", "starts_at": date(2026, 6, 1), "ends_at": date(2026, 6, 15)}
)
await client.async_create_activity(
    trip.id,
    {
        "name": "Colosseum Tour",
        "activity_type": "tour",
        "starts_at": datetime(2026, 6, 3, 9, tzinfo=UTC),
        "timezone": "Europe/Rome",
    },
)
await client.async_update_trip(trip.id, {"description": "Summer vacation"})
await client.async_move_activity(trip.id, activity_id, to_trip_id=other_trip.id)
```

Updates use `PATCH`, so only the fields you pass change. Creating a trip, leg, stay, activity or category raises `TripsyDuplicateError` when Tripsy reports a duplicate `internal_identifier` (or category slug) instead of creating a second copy; Tripsy doesn't say which existing object it matched. Create methods otherwise return the new object. Moves and `async_update_document` return `None` because Tripsy answers them with an empty body.

### Documents and booking emails

Documents and booking emails belong to a trip or to one item in it. Address an item with exactly one of `activity_id`, `hosting_id` or `transportation_id`:

```python
docs = await client.async_get_documents(trip.id)  # whole trip
docs = await client.async_get_documents(trip.id, hosting_id=101)  # one stay

document = await client.async_upload_document(
    trip.id,
    pdf_bytes,
    filename="booking.pdf",
    content_type="application/pdf",
    title="Hotel confirmation",
    hosting_id=101,
)
link = await client.async_get_document_download(document.id)  # short-lived URL
```

`async_upload_document` prepares the upload, sends the bytes to storage, then attaches the file. Your Tripsy token is never sent to the storage server. Sending the bytes has its own `upload_timeout` (5 minutes by default), separate from the client's per-request timeout. With `None` there's no overall limit, but the upload still fails if getting a connection takes over 60 seconds, or if the storage server goes 60 seconds without sending any of its reply once the bytes are sent. These limits apply only when there's no overall timeout. Upload URLs must be HTTPS; plain HTTP is accepted only to `localhost`, for local test servers. Reading or changing documents needs a Tripsy Pro trip owner.

Move a document with exactly one destination, such as `async_move_document(document.id, to_hosting_id=102)`.

### Without signing in

`async_login`, `async_signup`, `async_request_password_reset`, `async_confirm_password_reset`, `async_verify_email`, `async_prepare_public_upload` (profile photos and trip covers) and `async_register_client` (OAuth) take an `aiohttp` session and need no token.

### OAuth

Tripsy's authorization server at `https://my.tripsy.app` supports Authorization Code with PKCE and open client registration. Register a public client with `async_register_client`, run the flow with your OAuth library, then subclass `AbstractAuth` to supply access tokens. The `Bearer` scheme is used automatically:

```python
from aiotripsy import AbstractAuth


class MyOAuth(AbstractAuth):
    async def async_get_access_token(self) -> str:
        await self._oauth_session.async_ensure_token_valid()
        return self._oauth_session.token["access_token"]
```

The token is fetched before each request, outside aiotripsy's error mapping, so exceptions from `async_get_access_token` reach your code unchanged. That lets you tell a revoked refresh token from a network failure; raise `TripsyAuthenticationError` there if the user has to sign in again.

### Incremental sync

List methods follow pagination up to `max_pages` pages of 100 (50 by default, at least 1, set on `TripsyClient`) and raise `TripsyResponseError` past that rather than return a partial list.

Pages are fetched one at a time by page number, so a list isn't a consistent snapshot: an item created or deleted mid-fetch can shift the pages, so another item may be skipped or appear twice. Merge by `id`, and the next poll picks up anything missed.

List methods for trips, items, documents and booking emails take `updated_since`. Tripsy subtracts two days from it server-side, so results overlap with earlier polls: merge them by `id`. Deletions are fetched separately:

```python
changed = await client.async_get_transportations(trip_id, updated_since=last_poll)
deleted = await client.async_get_deleted_transportation_ids(trip_id, updated_since=last_poll)
```

## Coverage

| Area | Methods |
| --- | --- |
| Account | `async_get_me`, `async_update_me`, `async_get_auth_user`, `async_update_auth_user`, `async_change_password`, `async_logout` |
| Extra email addresses | `async_get_emails`, `async_add_email`, `async_delete_email` |
| Email inbox | `async_get_automation_emails`, `async_get_automation_email`, `async_update_automation_email`, `async_delete_automation_email` |
| Trips | `async_get_trips`, `async_get_deleted_trip_ids`, `async_get_trip`, `async_create_trip`, `async_update_trip`, `async_delete_trip` |
| Legs, stays, activities | `async_get_<items>`, `async_get_deleted_<item>_ids`, `async_get_<item>`, `async_create_<item>`, `async_update_<item>`, `async_move_<item>`, `async_delete_<item>` |
| Expenses | `async_get_expenses`, `async_get_expense`, `async_create_expense`, `async_update_expense`, `async_delete_expense` |
| Collaborators and guests | `async_get_collaborators`, `async_update_collaborator_permissions`, `async_remove_collaborator`, `async_get_favorites`, `async_invite_guest` |
| Categories | `async_get_categories`, `async_get_category`, `async_create_category`, `async_update_category`, `async_delete_category` |
| Documents | `async_get_documents`, `async_get_deleted_document_ids`, `async_get_document`, `async_get_document_download`, `async_attach_document`, `async_upload_document`, `async_update_document`, `async_move_document`, `async_delete_document` |
| Booking emails | `async_get_booking_emails`, `async_get_deleted_booking_email_ids`, `async_get_booking_email` |
| Storage | `async_prepare_upload`, `async_upload_to_storage` |

Not wrapped, on purpose:

- **Aliases and legacy routes:**
  - `POST /v1/auth`, an alias of `POST /auth`
  - `POST /auth/login/`, an older login that returns the same token
  - `GET /v1/trip/{id}/collaborator/{user_id}`, which returns the whole member list
  - the per-parent document title updates, which `async_update_document` supersedes
- **`PUT`.** Updates use `PATCH`, which covers the same fields.
- **v1 list reads.** `GET /v1/trips` and the v1 item lists are superseded by the paginated v2 routes. Booking emails come from the dedicated email routes.
- **Field filtering (`fields=`).** Models already tolerate missing fields.

## Errors

| Exception | Meaning |
| --- | --- |
| `TripsyAuthenticationError` | Token or credentials rejected (HTTP 401, or a failed login) |
| `TripsyDuplicateError` | A create matched an existing `internal_identifier` or category slug, so nothing was created |
| `TripsyConnectionError` | Network failure, timeout or HTTP 5xx; usually transient. `.status` is set for 5xx, and the message names the failure, such as `ClientConnectorCertificateError` |
| `TripsyRateLimitError` | Tripsy is throttling you (HTTP 429). A `TripsyConnectionError`; `.retry_after` holds the seconds to wait (at most a day), or `None` if Tripsy didn't say or sent something unreadable |
| `TripsyValidationError` | Tripsy rejected the data (HTTP 400); `.errors` maps field names, or `non_field_errors`, to messages |
| `TripsyForbiddenError` | Not allowed (HTTP 403), including documents without Tripsy Pro |
| `TripsyNotFoundError` | Missing, deleted or not yours (HTTP 404) |
| `TripsyResponseError` | Any other error status, an unexpected redirect, a failed storage upload, or a response that couldn't be parsed |

The validation, forbidden and not-found errors are subclasses of `TripsyResponseError`, and everything inherits from `TripsyError`. Response and authentication errors carry `.status` and the parsed `.body`, including those aiotripsy reclassifies: a failed login (400, or 403 for a blocked account), a bad verification link and a rejected extra email address; for a 403, `body["detail"]` says whether the problem is membership or a missing Pro subscription. Messages name the request, such as `GET /v1/me: HTTP 404 ('Not found.')`, and quote at most 200 characters of Tripsy's explanation.

Timeouts are aiotripsy's own: the `timeout` on `TripsyClient` and on each public helper replaces your session's `ClientTimeout` for that request, so a shorter session timeout doesn't cut them off.

`TripsyResponseError` is raised for a successful response that isn't JSON, isn't the expected object or list, or has a field aiotripsy can't read as its declared type: a date or time, true/false, an integer, or a list. Those values are rejected rather than coerced. Parsing is otherwise lenient, so it can't catch everything: unknown fields are ignored, missing ones get defaults, and text and decimal fields accept whatever Tripsy sends. Responses larger than 32 MiB are refused as well; set `max_response_bytes` on `TripsyClient` to change that. Passing an ID that isn't an integer raises `ValueError`, and passing a `datetime` for a trip's `starts_at` or `ends_at` raises `TypeError`; both happen before any request is sent.

Redirects are never followed, so request bodies such as passwords only go to the host you configured.

Secrets are left out of model `repr`s so they don't end up in logs:

- signed URLs and upload credentials: `DocumentDownload.download_url`, `Document.temp_read_url`, and `UploadTicket.upload_url`, `headers` and `upload_token`
- booking references: `provider_reservation_code` on legs, stays and activities, and `Transportation.provider_url`
- email contents: `content` and `body_preview` on booking and inbox emails, and `EmailAttachment.payload`
- `Document.url`, which can be a share link
- the profile's calendar feed and anonymous email identifiers

`dataclasses.asdict()` and attribute access still include them.

## Logging

aiotripsy logs each request at `DEBUG` on the `aiotripsy` logger: method, path, query, status and elapsed time. It never logs bodies, tokens or storage URLs.

## Times

Timestamps are parsed as timezone-aware UTC `datetime`s. Legs, stays and activities also expose local times (`departure_local`, `arrival_local`, `starts_local`, `ends_local`) in the item's own IANA time zone, falling back to UTC if the zone is missing or unknown. Trip dates are plain `date`s, and `Trip.dates` is `None` for undated trips.

## Development

```bash
uv sync
uv run pytest --cov
uv run ruff check . && uv run mypy
```

Release builds install hatchling and its dependencies by hash from `build-constraints.txt`. Regenerate it whenever `build-system.requires` changes:

```bash
echo "hatchling==1.33.0" | uv pip compile - --generate-hashes --universal --python-version 3.13 --no-header -o build-constraints.txt
```

Tests run against a local fake Tripsy server (`tests/conftest.py`) with response bodies taken from the examples in Tripsy's API docs (`tests/payloads.py`). Scrub any real API response of personal data before adding it as a fixture.

## License

MIT
