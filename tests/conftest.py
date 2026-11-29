"""A fake integrations API over real HTTPS, for the client's tests."""

from __future__ import annotations

import json
import ssl
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import aiohttp
import pytest
import trustme
from aiohttp import web
from aiohttp.test_utils import TestServer

from steronix import SteronixClient

TOKEN = "stx_" + "a" * 64

DEVICE: dict[str, Any] = {
    "id": "fa5fd3ae-4d2e-4d58-b5e5-19ed5497680f",
    "serial": "310000001",
    "name": "Osiedle Nowa",
    "model": "310",
    "modelName": "Steronix Pro",
    "firmwareVersion": "2.11.1",
    "online": True,
    "lastSeenAt": "2026-11-29T19:17:55.624068Z",
    "in1": False,
    "in2": False,
    "relays": [
        {"number": 1, "name": "Brama", "allowed": True},
        {"number": 2, "name": "Szlaban", "allowed": True},
    ],
    "inputs": [
        {"number": 1, "name": "Input 1", "active": False},
        {"number": 2, "active": False},
    ],
}

TOKEN_INFO: dict[str, Any] = {
    "id": "01a228bb-adfe-74a3-9dfa-3dadd9558c88",
    "name": "HA Dima",
    "kind": "home_assistant",
    "deviceId": DEVICE["id"],
    "relays": [1, 2],
    "expiresAt": "2026-12-06T19:15:17.14Z",
}

Handler = Callable[[web.Request], Awaitable[web.StreamResponse]]


@dataclass
class FakeApi:
    """Routes answer with what a test puts in ``handlers``; requests are kept."""

    handlers: dict[tuple[str, str], Handler] = field(default_factory=dict)
    requests: list[web.Request] = field(default_factory=list)
    bodies: list[Any] = field(default_factory=list)

    def on(self, method: str, path: str, handler: Handler) -> None:
        self.handlers[(method, path)] = handler

    async def dispatch(self, request: web.Request) -> web.StreamResponse:
        self.requests.append(request)
        self.bodies.append(await request.json() if request.can_read_body else None)
        handler = self.handlers.get((request.method, request.path))
        if handler is None:
            return web.json_response({"code": "NOT_FOUND"}, status=404)
        return await handler(request)


def problem(status: int, code: str, *, content_type: str = "application/json") -> web.Response:
    body = {
        "type": "https://docs.evo-lab.cloud/api/problems/x",
        "status": status,
        "title": "T",
        "detail": f"detail of {code}",
        "instance": "/api/integrations/v1/x",
        "timestamp": 1795979967,
        "code": code,
    }
    return web.Response(status=status, text=json.dumps(body), content_type=content_type)


@pytest.fixture(scope="session")
def ca() -> trustme.CA:
    return trustme.CA()


@pytest.fixture
def api() -> FakeApi:
    return FakeApi()


@pytest.fixture
async def server(api: FakeApi, ca: trustme.CA) -> AsyncIterator[TestServer]:
    app = web.Application()
    app.router.add_route("*", "/{tail:.*}", api.dispatch)
    server_ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    ca.issue_cert("127.0.0.1").configure_cert(server_ctx)
    srv = TestServer(app, scheme="https", host="127.0.0.1")
    await srv.start_server(ssl=server_ctx)
    yield srv
    await srv.close()


@pytest.fixture
async def session(ca: trustme.CA) -> AsyncIterator[aiohttp.ClientSession]:
    client_ctx = ssl.create_default_context()
    ca.configure_trust(client_ctx)
    async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=client_ctx)) as s:
        yield s


@pytest.fixture
def base_url(server: TestServer) -> str:
    return f"https://127.0.0.1:{server.port}/api/integrations/v1"


@pytest.fixture
def client(session: aiohttp.ClientSession, base_url: str) -> SteronixClient:
    return SteronixClient(session, TOKEN, base_url=base_url)
