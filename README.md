# aiotripsy

Async Python client for the [Tripsy](https://tripsy.app) public API, built for the
Tripsy Home Assistant integration.

It is read-only and covers what a home-automation client needs: the current user,
trips, transportations (flights, trains, cars), hostings (stays) and activities, with
incremental sync via `updatedSince`.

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
    token = await async_login(
        session, "you@example.com", "password"
    )  # store the token, not the password
    client = TripsyClient(TokenAuth(session, token))

    me = await client.async_get_me()
    for trip in await client.async_get_trips():
        print(trip.name, trip.dates)
        for leg in await client.async_get_transportations(trip.id):
            print(" ", leg.transport_number, leg.departure_local, leg.departure_gate)
```

### OAuth

For OAuth 2 (Authorization Code + PKCE against `https://my.tripsy.app`), subclass
`AbstractAuth` and return a fresh access token. The `Bearer` scheme is used automatically:

```python
from aiotripsy import AbstractAuth


class MyOAuth(AbstractAuth):
    async def async_get_access_token(self) -> str:
        await self._oauth_session.async_ensure_token_valid()
        return self._oauth_session.token["access_token"]
```

### Incremental sync

Every list method takes `updated_since`. Tripsy subtracts two days from it server-side,
so results overlap with earlier polls: merge them by `id`. Deletions are fetched
separately:

```python
changed = await client.async_get_transportations(trip_id, updated_since=last_poll)
deleted = await client.async_get_deleted_transportation_ids(trip_id, updated_since=last_poll)
```

## Errors

| Exception | Meaning |
| --- | --- |
| `TripsyAuthenticationError` | Token or credentials rejected (HTTP 401, or a failed login) |
| `TripsyConnectionError` | Network failure, timeout, or HTTP 5xx; usually transient |
| `TripsyResponseError` | Other 4xx, unexpected shape, or non-JSON; has `.status` |

All inherit from `TripsyError`.

## Times

Timestamps are parsed as timezone-aware UTC `datetime`s. Each model also exposes local
times (`departure_local`, `arrival_local`, `starts_local`, `ends_local`) converted with the
item's own IANA timezone, falling back to UTC if the zone is missing or unknown. Trip
dates are plain `date`s; `Trip.dates` is `None` for undated trips.

## Development

```bash
uv sync
uv run pytest --cov
uv run ruff check . && uv run mypy
```

Tests run against a local fake Tripsy server (`tests/conftest.py`) using fixtures derived
from the examples in Tripsy's API docs. Real API responses must be scrubbed of personal
data before being added as fixtures.

## License

MIT
