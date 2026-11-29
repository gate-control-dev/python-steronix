"""SteronixClient against a fake integrations API over HTTPS."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import aiohttp
import pytest
from aiohttp import web

from steronix import (
    Actor,
    ActorType,
    SteronixAuthenticationError,
    SteronixBadRequestError,
    SteronixClient,
    SteronixConnectionError,
    SteronixDeviceOfflineError,
    SteronixInvalidResponseError,
    SteronixNoAnswerError,
    SteronixRateLimitError,
    SteronixRelayBlockedError,
    SteronixRelayNotAllowedError,
    SteronixResponseError,
    SteronixUnavailableError,
    check_base_url,
)
from steronix.client import _retry_after

from .conftest import DEVICE, TOKEN, TOKEN_INFO, FakeApi, problem

P = "/api/integrations/v1"


def ok(data: object, **headers: str) -> web.Response:
    return web.json_response(data, headers=headers)


# --- base URL and token ------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "http://evo-lab.cloud/api/integrations/v1",
        "ftp://evo-lab.cloud",
        "evo-lab.cloud/api",
        "https:///api",
        "https://evo-lab.cloud/api?x=1",
        "https://evo-lab.cloud/api#f",
        "https://u:p@evo-lab.cloud/api",
    ],
)
def test_only_https_base_urls(url: str) -> None:
    with pytest.raises(ValueError):  # noqa: PT011
        check_base_url(url)


def test_base_url_trailing_slash() -> None:
    assert str(check_base_url("https://evo-lab.cloud/api/integrations/v1/")) == (
        "https://evo-lab.cloud/api/integrations/v1"
    )


async def test_empty_token_refused(session: aiohttp.ClientSession) -> None:
    with pytest.raises(ValueError, match="token"):
        SteronixClient(session, "  ")


async def test_repr_hides_token(client: SteronixClient) -> None:
    assert TOKEN not in repr(client)
    assert "127.0.0.1" in repr(client)


# --- GET /token --------------------------------------------------------------


async def test_get_token(client: SteronixClient, api: FakeApi) -> None:
    async def handler(_: web.Request) -> web.Response:
        return ok(TOKEN_INFO)

    api.on("GET", f"{P}/token", handler)
    info = await client.get_token()
    assert info.name == "HA Dima"
    assert info.kind == "home_assistant"
    assert info.device_id == DEVICE["id"]
    assert info.relays == (1, 2)
    assert info.expires_at == datetime(2026, 12, 6, 19, 15, 17, 140000, tzinfo=UTC)
    req = api.requests[0]
    assert req.headers["Authorization"] == f"Bearer {TOKEN}"
    assert req.headers["Accept"] == "application/json"


async def test_token_without_expiry(client: SteronixClient, api: FakeApi) -> None:
    async def handler(_: web.Request) -> web.Response:
        return ok({k: v for k, v in TOKEN_INFO.items() if k != "expiresAt"})

    api.on("GET", f"{P}/token", handler)
    assert (await client.get_token()).expires_at is None


# --- GET /device -------------------------------------------------------------


async def test_get_device(client: SteronixClient, api: FakeApi) -> None:
    async def handler(_: web.Request) -> web.Response:
        return ok(DEVICE, ETag='"abc"')

    api.on("GET", f"{P}/device", handler)
    result = await client.get_device()
    d = result.device
    assert result.etag == '"abc"'
    assert (d.name, d.serial, d.model, d.model_name, d.firmware_version) == (
        "Osiedle Nowa",
        "310000001",
        "310",
        "Steronix Pro",
        "2.11.1",
    )
    assert d.online is True
    assert d.relay(1) is not None
    assert d.relay(1).name == "Brama"  # type: ignore[union-attr]
    assert d.relay(3) is None
    assert d.input(2) is not None
    assert d.input(2).name is None  # type: ignore[union-attr]
    assert d.input(2).active is False  # type: ignore[union-attr]
    assert api.requests[0].query_string == ""
    assert "If-None-Match" not in api.requests[0].headers


async def test_wait_for_change_sends_etag_and_wait(client: SteronixClient, api: FakeApi) -> None:
    async def handler(req: web.Request) -> web.Response:
        assert req.query["wait"] == "30"
        assert req.headers["If-None-Match"] == '"abc"'
        return ok({**DEVICE, "online": False}, ETag='"def"')

    api.on("GET", f"{P}/device", handler)
    result = await client.wait_for_change('"abc"')
    assert result is not None
    assert result.device.online is False
    assert result.etag == '"def"'


async def test_wait_for_change_304_is_none(client: SteronixClient, api: FakeApi) -> None:
    async def handler(_: web.Request) -> web.Response:
        return web.Response(status=304, headers={"ETag": '"abc"'})

    api.on("GET", f"{P}/device", handler)
    assert await client.wait_for_change('"abc"', wait=5) is None
    assert api.requests[0].query["wait"] == "5"


@pytest.mark.parametrize("wait", [0, 31, -1])
async def test_wait_bounds(client: SteronixClient, wait: int) -> None:
    with pytest.raises(ValueError, match="wait"):
        await client.wait_for_change('"abc"', wait=wait)


async def test_wait_needs_etag(client: SteronixClient) -> None:
    with pytest.raises(ValueError, match="etag"):
        await client.wait_for_change("")


async def test_wait_ended_token_is_401(client: SteronixClient, api: FakeApi) -> None:
    async def handler(_: web.Request) -> web.Response:
        return problem(401, "UNAUTHORIZED")

    api.on("GET", f"{P}/device", handler)
    with pytest.raises(SteronixAuthenticationError):
        await client.wait_for_change('"abc"')


# --- POST /relays/{relay}/open -----------------------------------------------


async def test_open_relay(client: SteronixClient, api: FakeApi) -> None:
    async def handler(_: web.Request) -> web.Response:
        return ok({"result": "opened", "openNumber": 217, "relay": 1})

    api.on("POST", f"{P}/relays/1/open", handler)
    actor = Actor(ActorType.USER, id="u1", name="  Dima ", login="dima-test")
    result = await client.open_relay(1, actor, idempotency_key="press-1")
    assert (result.result, result.open_number, result.relay) == ("opened", 217, 1)
    req = api.requests[0]
    assert req.headers["Idempotency-Key"] == "press-1"
    assert req.headers["Content-Type"].startswith("application/json")
    assert api.bodies[0] == {
        "actor": {"type": "user", "id": "u1", "name": "Dima", "login": "dima-test"}
    }


async def test_open_makes_a_key_per_press(client: SteronixClient, api: FakeApi) -> None:
    async def handler(_: web.Request) -> web.Response:
        return ok({"result": "opened", "openNumber": 1, "relay": 2})

    api.on("POST", f"{P}/relays/2/open", handler)
    await client.open_relay(2, Actor.automation())
    await client.open_relay(2, Actor.automation())
    keys = [r.headers["Idempotency-Key"] for r in api.requests]
    assert len(set(keys)) == 2
    assert all(len(k) == 32 for k in keys)
    assert api.bodies[0] == {"actor": {"type": "automation"}}


@pytest.mark.parametrize("relay", [0, 3])
async def test_open_relay_number(client: SteronixClient, relay: int) -> None:
    with pytest.raises(ValueError, match="relay"):
        await client.open_relay(relay, Actor.automation())


@pytest.mark.parametrize("key", ["", "a b", "x" * 65, "ключ"])
async def test_open_bad_idempotency_key(client: SteronixClient, key: str) -> None:
    with pytest.raises(ValueError, match="idempotency_key"):
        await client.open_relay(1, Actor.automation(), idempotency_key=key)


@pytest.mark.parametrize(
    ("status", "code", "error"),
    [
        (400, "VALIDATION_ERROR", SteronixBadRequestError),
        (401, "UNAUTHORIZED", SteronixAuthenticationError),
        (403, "RELAY_NOT_ALLOWED", SteronixRelayNotAllowedError),
        (409, "DEVICE_OFFLINE", SteronixDeviceOfflineError),
        (409, "RELAY_BLOCKED", SteronixRelayBlockedError),
        (429, "TOO_MANY_REQUESTS", SteronixRateLimitError),
        (503, "SERVICE_UNAVAILABLE", SteronixUnavailableError),
        (504, "NO_ANSWER", SteronixNoAnswerError),
        (409, "SOMETHING_NEW", SteronixResponseError),
        (500, "INTERNAL", SteronixResponseError),
    ],
)
async def test_open_errors(
    client: SteronixClient,
    api: FakeApi,
    status: int,
    code: str,
    error: type[SteronixResponseError],
) -> None:
    async def handler(_: web.Request) -> web.Response:
        return problem(status, code)

    api.on("POST", f"{P}/relays/1/open", handler)
    with pytest.raises(error) as info:
        await client.open_relay(1, Actor.automation())
    assert type(info.value) is error
    assert info.value.status == status
    assert info.value.code == code
    assert info.value.problem is not None
    assert info.value.problem.detail == f"detail of {code}"
    assert code in str(info.value)
    # Never retried on its own.
    assert len(api.requests) == 1


async def test_edge_problem_json_read_too(client: SteronixClient, api: FakeApi) -> None:
    async def handler(_: web.Request) -> web.Response:
        return problem(401, "UNAUTHORIZED", content_type="application/problem+json")

    api.on("GET", f"{P}/token", handler)
    with pytest.raises(SteronixAuthenticationError) as info:
        await client.get_token()
    assert info.value.code == "UNAUTHORIZED"


async def test_edge_429_without_body(client: SteronixClient, api: FakeApi) -> None:
    async def handler(_: web.Request) -> web.Response:
        return web.Response(status=429, headers={"Retry-After": "7"})

    api.on("POST", f"{P}/relays/1/open", handler)
    with pytest.raises(SteronixRateLimitError) as info:
        await client.open_relay(1, Actor.automation())
    assert info.value.problem is None
    assert info.value.retry_after == 7.0
    assert str(info.value) == "HTTP 429"


async def test_backend_429_with_body(client: SteronixClient, api: FakeApi) -> None:
    async def handler(_: web.Request) -> web.Response:
        resp = problem(429, "TOO_MANY_REQUESTS")
        resp.headers["Retry-After"] = "2"
        return resp

    api.on("POST", f"{P}/relays/1/open", handler)
    with pytest.raises(SteronixRateLimitError) as info:
        await client.open_relay(1, Actor.automation())
    assert info.value.retry_after == 2.0
    assert info.value.code == "TOO_MANY_REQUESTS"


async def test_error_body_not_json(client: SteronixClient, api: FakeApi) -> None:
    async def handler(_: web.Request) -> web.Response:
        return web.Response(status=502, text="<html>bad gateway</html>")

    api.on("GET", f"{P}/device", handler)
    with pytest.raises(SteronixResponseError) as info:
        await client.get_device()
    assert info.value.status == 502
    assert info.value.problem is None


async def test_error_body_json_not_object(client: SteronixClient, api: FakeApi) -> None:
    async def handler(_: web.Request) -> web.Response:
        return web.json_response(["x"], status=500)

    api.on("GET", f"{P}/device", handler)
    with pytest.raises(SteronixResponseError) as info:
        await client.get_device()
    assert info.value.problem is None


async def test_redirect_not_followed(client: SteronixClient, api: FakeApi) -> None:
    async def handler(_: web.Request) -> web.Response:
        return web.Response(status=302, headers={"Location": "https://elsewhere.example/"})

    api.on("GET", f"{P}/token", handler)
    with pytest.raises(SteronixResponseError) as info:
        await client.get_token()
    assert info.value.status == 302
    assert len(api.requests) == 1


# --- broken answers and transport ---------------------------------------------


async def test_success_not_json(client: SteronixClient, api: FakeApi) -> None:
    async def handler(_: web.Request) -> web.Response:
        return web.Response(text="nope")

    api.on("GET", f"{P}/token", handler)
    with pytest.raises(SteronixInvalidResponseError):
        await client.get_token()


async def test_success_missing_field(client: SteronixClient, api: FakeApi) -> None:
    async def handler(_: web.Request) -> web.Response:
        return ok({k: v for k, v in DEVICE.items() if k != "relays"})

    api.on("GET", f"{P}/device", handler)
    with pytest.raises(SteronixInvalidResponseError, match="relays"):
        await client.get_device()


async def test_timeout(session: aiohttp.ClientSession, base_url: str, api: FakeApi) -> None:
    async def handler(_: web.Request) -> web.Response:
        await asyncio.sleep(1)
        return ok(TOKEN_INFO)

    api.on("GET", f"{P}/token", handler)
    client = SteronixClient(session, TOKEN, base_url=base_url, request_timeout=0.1)
    with pytest.raises(SteronixConnectionError, match="timed out"):
        await client.get_token()


async def test_unreachable(session: aiohttp.ClientSession) -> None:
    client = SteronixClient(session, TOKEN, base_url="https://127.0.0.1:1/api/integrations/v1")
    with pytest.raises(SteronixConnectionError):
        await client.get_token()


async def test_untrusted_certificate(base_url: str) -> None:
    async with aiohttp.ClientSession() as plain:
        client = SteronixClient(plain, TOKEN, base_url=base_url)
        with pytest.raises(SteronixConnectionError):
            await client.get_token()


# --- Retry-After ---------------------------------------------------------------


def test_retry_after_forms() -> None:
    now = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
    assert _retry_after(None) is None
    assert _retry_after(" 3 ") == 3.0
    assert _retry_after(format_datetime(now + timedelta(seconds=10), usegmt=True), now) == 10.0
    assert _retry_after(format_datetime(now - timedelta(seconds=10), usegmt=True), now) == 0.0
    assert _retry_after("soon") is None
