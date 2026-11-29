"""The async client of the Steronix integrations API (integrations-v1.1.0)."""

from __future__ import annotations

import json
import re
import uuid
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import aiohttp
from multidict import CIMultiDictProxy
from yarl import URL

from .const import DEFAULT_BASE_URL, DEFAULT_REQUEST_TIMEOUT, MAX_WAIT, OPEN_TIMEOUT, RELAYS
from .exceptions import (
    Problem,
    SteronixAuthenticationError,
    SteronixBadRequestError,
    SteronixConnectionError,
    SteronixDeviceOfflineError,
    SteronixInvalidResponseError,
    SteronixNoAnswerError,
    SteronixRateLimitError,
    SteronixRelayBlockedError,
    SteronixRelayNotAllowedError,
    SteronixResponseError,
    SteronixUnavailableError,
)
from .models import Actor, Device, DeviceResult, OpenResult, TokenInfo

_IDEMPOTENCY_KEY = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")

# A waiting request may take the whole wait; the client allows that plus a
# plain request's time.
_WAIT_SLACK = DEFAULT_REQUEST_TIMEOUT


def check_base_url(base_url: str) -> URL:
    """The base URL as the client uses it; ``ValueError`` unless it is HTTPS.

    The token must never travel in clear: a redirect from ``http://`` comes
    after the token was already sent.
    """
    url = URL(base_url)
    if url.scheme != "https":
        raise ValueError("the base URL must start with https://")
    if not url.host:
        raise ValueError("the base URL has no host")
    if url.query_string or url.fragment or url.user or url.password:
        raise ValueError("the base URL must not have a query, a fragment or credentials")
    return url.with_path(url.path.rstrip("/"))


class SteronixClient:
    """Read one Steronix device and open its relays with an integration token.

    The token is created on the portal's Controls → Integrations and is for
    one device. It is opaque: the client does not check its shape.

    The client never retries an open and never follows a redirect.
    """

    def __init__(
        self,
        session: aiohttp.ClientSession,
        token: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        request_timeout: float = DEFAULT_REQUEST_TIMEOUT,
    ) -> None:
        if not token or not token.strip():
            raise ValueError("the token is empty")
        self._session = session
        self._token = token.strip()
        self._base_url = check_base_url(base_url)
        self._request_timeout = request_timeout

    def __repr__(self) -> str:
        # Never show the token.
        return f"SteronixClient(base_url={str(self._base_url)!r})"

    @property
    def base_url(self) -> str:
        return str(self._base_url)

    async def get_token(self) -> TokenInfo:
        """What the token may do: its name, relays, expiry and device."""
        _, _, data = await self._request("GET", "/token")
        return TokenInfo.from_json(data)

    async def get_device(self) -> DeviceResult:
        """The device's state now, with the ETag to wait for its next change."""
        _, headers, data = await self._request("GET", "/device")
        return DeviceResult(Device.from_json(data), headers.get("ETag"))

    async def wait_for_change(self, etag: str, *, wait: int = MAX_WAIT) -> DeviceResult | None:
        """Wait up to ``wait`` seconds for the device to differ from ``etag``.

        Returns the new state as soon as it differs, or ``None`` when nothing
        changed within the wait (304). A token that ended while the request
        waited raises ``SteronixAuthenticationError``.
        """
        if not 1 <= wait <= MAX_WAIT:
            raise ValueError(f"wait must be 1 to {MAX_WAIT} seconds")
        if not etag:
            raise ValueError("etag is empty")
        status, headers, data = await self._request(
            "GET",
            "/device",
            params={"wait": str(wait)},
            headers={"If-None-Match": etag},
            seconds=wait + _WAIT_SLACK,
        )
        if status == 304:
            return None
        return DeviceResult(Device.from_json(data), headers.get("ETag"))

    async def open_relay(
        self,
        relay: int,
        actor: Actor,
        *,
        idempotency_key: str | None = None,
    ) -> OpenResult:
        """Open a relay and wait for the device's answer.

        ``idempotency_key`` identifies one button press; a new random one is
        made when it is not given. Sending the same key again within 60 s
        returns the first answer and opens nothing.

        Raises ``SteronixNoAnswerError`` when the device did not answer in
        time: whether the relay opened is unknown, so this is never retried.
        """
        if relay not in RELAYS:
            raise ValueError(f"relay must be one of {RELAYS}")
        key = idempotency_key if idempotency_key is not None else uuid.uuid4().hex
        if not _IDEMPOTENCY_KEY.match(key):
            raise ValueError("idempotency_key must be 1-64 characters of A-Z a-z 0-9 . _ : -")
        _, _, data = await self._request(
            "POST",
            f"/relays/{relay}/open",
            headers={"Idempotency-Key": key},
            json_body={"actor": actor.to_json()},
            seconds=OPEN_TIMEOUT,
        )
        return OpenResult.from_json(data)

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        json_body: dict[str, Any] | None = None,
        seconds: float | None = None,
    ) -> tuple[int, CIMultiDictProxy[str], Any]:
        url = self._base_url.with_path(self._base_url.path + path)
        if params:
            url = url.with_query(params)
        request_headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/json",
            **(headers or {}),
        }
        try:
            async with self._session.request(
                method,
                url,
                headers=request_headers,
                json=json_body,
                allow_redirects=False,
                timeout=aiohttp.ClientTimeout(total=seconds or self._request_timeout),
            ) as response:
                body = await response.read()
                status = response.status
                response_headers = response.headers
        except TimeoutError as err:
            raise SteronixConnectionError("the request to the Steronix API timed out") from err
        except aiohttp.ClientError as err:
            raise SteronixConnectionError(f"cannot reach the Steronix API: {err}") from err

        if status == 304:
            return status, response_headers, None
        if 200 <= status < 300:
            try:
                return status, response_headers, json.loads(body)
            except ValueError as err:
                raise SteronixInvalidResponseError("the answer is not JSON") from err
        raise _error(status, response_headers, body)


def _error(status: int, headers: CIMultiDictProxy[str], body: bytes) -> SteronixResponseError:
    problem = _problem(status, body)
    retry_after = _retry_after(headers.get("Retry-After"))
    code = problem.code if problem else None
    cls: type[SteronixResponseError] = SteronixResponseError
    if status == 400:
        cls = SteronixBadRequestError
    elif status == 401:
        cls = SteronixAuthenticationError
    elif status == 403 and code == "RELAY_NOT_ALLOWED":
        cls = SteronixRelayNotAllowedError
    elif status == 409 and code == "DEVICE_OFFLINE":
        cls = SteronixDeviceOfflineError
    elif status == 409 and code == "RELAY_BLOCKED":
        cls = SteronixRelayBlockedError
    elif status == 429:
        # From the backend with a body or from the edge without: alike.
        cls = SteronixRateLimitError
    elif status == 503:
        cls = SteronixUnavailableError
    elif status == 504 and code == "NO_ANSWER":
        cls = SteronixNoAnswerError
    return cls(status, problem, retry_after)


def _problem(status: int, body: bytes) -> Problem | None:
    """The problem body, read as JSON whatever its content type says."""
    if not body.strip():
        return None
    try:
        data = json.loads(body)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None

    def text(key: str) -> str | None:
        value = data.get(key)
        return value if isinstance(value, str) else None

    return Problem(
        status=status,
        code=text("code"),
        type=text("type"),
        title=text("title"),
        detail=text("detail"),
        instance=text("instance"),
    )


def _retry_after(value: str | None, now: datetime | None = None) -> float | None:
    """``Retry-After`` in seconds: delay-seconds or an HTTP date."""
    if value is None:
        return None
    value = value.strip()
    if value.isdigit():
        return float(value)
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return max(0.0, (when - (now or datetime.now(UTC))).total_seconds())


__all__ = ["SteronixClient", "check_base_url"]
