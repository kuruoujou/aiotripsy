"""Shared test helpers: JSON fixtures and a fake Tripsy HTTP server."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from aiotripsy import TokenAuth, TripsyClient


@dataclass
class RecordedRequest:
    """A request the fake server received."""

    method: str
    path: str
    query: dict[str, str]
    headers: dict[str, str]
    json: Any
    body: bytes


@dataclass
class _Route:
    status: int
    body: bytes
    content_type: str
    delay: float
    headers: dict[str, str] | None = None


@dataclass
class FakeTripsy:
    """Routes keyed by method, path and exact query string parameters."""

    url: str = ""
    requests: list[RecordedRequest] = field(default_factory=list)
    unmatched: list[str] = field(default_factory=list)
    _routes: dict[tuple[str, str, frozenset[tuple[str, str]]], _Route] = field(default_factory=dict)

    def add(
        self,
        method: str,
        path: str,
        *,
        query: dict[str, str] | None = None,
        json_body: Any = None,
        text: str | None = None,
        body: bytes | None = None,
        status: int = 200,
        content_type: str = "application/json",
        delay: float = 0,
        headers: dict[str, str] | None = None,
    ) -> None:
        """Register a canned response."""
        if body is None:
            body = (text if text is not None else json.dumps(json_body)).encode()
        key = (method, path, frozenset((query or {}).items()))
        self._routes[key] = _Route(status, body, content_type, delay, headers)

    async def handle(self, request: web.Request) -> web.Response:
        """Serve a registered response; unmatched calls fail the test at teardown."""
        body = await request.read()
        try:
            payload = json.loads(body) if body else None
        except ValueError:
            payload = None
        query = dict(request.query)
        self.requests.append(
            RecordedRequest(
                request.method, request.path, query, dict(request.headers), payload, body
            )
        )
        route = self._routes.get((request.method, request.path, frozenset(query.items())))
        if route is None:
            # 418 maps to no specific aiotripsy error, and teardown fails the test.
            self.unmatched.append(f"{request.method} {request.path_qs}")
            return web.Response(status=418, text="unmatched")
        if route.delay:
            await asyncio.sleep(route.delay)
        headers = dict(route.headers or {})
        # A Content-Type header can carry parameters, such as an odd charset.
        content_type = None if "Content-Type" in headers else route.content_type
        return web.Response(
            status=route.status, body=route.body, content_type=content_type, headers=headers
        )


@pytest.fixture
async def fake() -> AsyncIterator[FakeTripsy]:
    fake_api = FakeTripsy()
    app = web.Application()
    app.router.add_route("*", "/{tail:.*}", fake_api.handle)
    server = TestServer(app)
    await server.start_server()
    fake_api.url = str(server.make_url("")).rstrip("/")
    try:
        yield fake_api
    finally:
        await server.close()
    assert not fake_api.unmatched, f"requests with no registered route: {fake_api.unmatched}"


@pytest.fixture
async def session() -> AsyncIterator[aiohttp.ClientSession]:
    async with aiohttp.ClientSession() as client_session:
        yield client_session


@pytest.fixture
def client(session: aiohttp.ClientSession, fake: FakeTripsy) -> TripsyClient:
    return TripsyClient(TokenAuth(session, "secret-token", host=fake.url))
