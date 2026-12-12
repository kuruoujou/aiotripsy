"""Shared test helpers: JSON fixtures and a fake Tripsy HTTP server."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> Any:
    """Load a JSON fixture by file name."""
    return json.loads((FIXTURES / name).read_text())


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
    body: str
    content_type: str
    delay: float


@dataclass
class FakeTripsy:
    """Routes keyed by method, path and exact query string parameters."""

    url: str = ""
    requests: list[RecordedRequest] = field(default_factory=list)
    _routes: dict[tuple[str, str, frozenset[tuple[str, str]]], _Route] = field(default_factory=dict)

    def add(
        self,
        method: str,
        path: str,
        *,
        query: dict[str, str] | None = None,
        json_body: Any = None,
        text: str | None = None,
        status: int = 200,
        content_type: str = "application/json",
        delay: float = 0,
    ) -> None:
        """Register a canned response."""
        body = text if text is not None else json.dumps(json_body)
        key = (method, path, frozenset((query or {}).items()))
        self._routes[key] = _Route(status, body, content_type, delay)

    async def handle(self, request: web.Request) -> web.Response:
        """Serve a registered response, or 599 so unmatched calls fail loudly."""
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
            return web.Response(status=599, text=f"unmatched {request.method} {request.path_qs}")
        if route.delay:
            await asyncio.sleep(route.delay)
        return web.Response(status=route.status, text=route.body, content_type=route.content_type)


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


@pytest.fixture
async def session() -> AsyncIterator[aiohttp.ClientSession]:
    async with aiohttp.ClientSession() as client_session:
        yield client_session
