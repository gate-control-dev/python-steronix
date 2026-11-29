"""Follow a device: long polling, with plain polling as the fallback."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable

from .client import SteronixClient
from .const import MAX_WAIT
from .exceptions import (
    SteronixAuthenticationError,
    SteronixError,
    SteronixRateLimitError,
)
from .models import Device, DeviceResult

_LOGGER = logging.getLogger(__name__)

#: Plain polling interval while long polling does not work, in seconds.
DEFAULT_FALLBACK_INTERVAL = 10.0

#: How long the watcher stays on plain polling before it tries long polling
#: again, in seconds.
DEFAULT_LONG_POLL_RETRY = 300.0

Sleep = Callable[[float], Awaitable[None]]


class DeviceWatcher:
    """Yield the device's state at start and after every change.

    It asks ``GET /device?wait=…`` with the last ``ETag``; the server answers
    as soon as the state changes, else after the wait with 304, and the
    watcher asks again at once. When long polling fails, it polls every
    ``fallback_interval`` seconds and tries long polling again after
    ``long_poll_retry`` seconds.

    ``updates()`` yields a ``Device`` for each new state and a
    ``SteronixError`` for a failure it keeps going after (the API cannot be
    reached, 503, 429, an unexpected answer), so the caller can show the
    device as unavailable. After a failure the next successful read is
    yielded even if the state did not change. A ``SteronixAuthenticationError``
    is raised and ends the watch: the token no longer works.
    """

    def __init__(
        self,
        client: SteronixClient,
        *,
        wait: int = MAX_WAIT,
        fallback_interval: float = DEFAULT_FALLBACK_INTERVAL,
        long_poll_retry: float = DEFAULT_LONG_POLL_RETRY,
        sleep: Sleep = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not 1 <= wait <= MAX_WAIT:
            raise ValueError(f"wait must be 1 to {MAX_WAIT} seconds")
        if fallback_interval <= 0:
            raise ValueError("fallback_interval must be positive")
        self._client = client
        self._wait = wait
        self._fallback_interval = fallback_interval
        self._long_poll_retry = long_poll_retry
        self._sleep = sleep
        self._clock = clock
        self._etag: str | None = None
        self._last: Device | None = None
        self._failed = True  # nothing yielded yet: the first read is news
        self._fallback_since: float | None = None

    @property
    def long_polling(self) -> bool:
        """Whether the watcher is long polling now (not on the fallback)."""
        return self._fallback_since is None

    @property
    def device(self) -> Device | None:
        """The last state yielded."""
        return self._last

    async def updates(self) -> AsyncIterator[Device | SteronixError]:
        while True:
            try:
                result = await self._next()
            except SteronixAuthenticationError:
                raise
            except SteronixError as err:
                self._failed = True
                yield err
                await self._sleep(self._pause_after(err))
                continue
            if result is not None and self._is_news(result):
                self._failed = False
                self._last = result.device
                yield result.device

    async def _next(self) -> DeviceResult | None:
        if self._etag is None:
            # Start, or no ETag from the server: a plain read.
            if self._last is not None:
                await self._sleep(self._fallback_interval)
            return self._remember(await self._client.get_device())

        if self._fallback_since is not None:
            if self._clock() - self._fallback_since >= self._long_poll_retry:
                _LOGGER.debug("trying long polling again")
                self._fallback_since = None
            else:
                await self._sleep(self._fallback_interval)
                return self._remember(await self._client.get_device())

        try:
            result = await self._client.wait_for_change(self._etag, wait=self._wait)
        except SteronixAuthenticationError:
            raise
        except SteronixRateLimitError:
            # A limit, not a broken long poll: wait as told, stay on it.
            raise
        except SteronixError as err:
            _LOGGER.debug(
                "long polling failed (%s); polling every %ss", err, self._fallback_interval
            )
            self._fallback_since = self._clock()
            raise
        if result is None:
            # 304: no change within the wait. Still news after a failure.
            if self._failed and self._last is not None:
                return DeviceResult(self._last, self._etag)
            return None
        return self._remember(result)

    def _remember(self, result: DeviceResult) -> DeviceResult:
        self._etag = result.etag or None
        return result

    def _is_news(self, result: DeviceResult) -> bool:
        return self._failed or result.device != self._last

    def _pause_after(self, err: SteronixError) -> float:
        if isinstance(err, SteronixRateLimitError) and err.retry_after is not None:
            return max(err.retry_after, 1.0)
        # The fallback read sleeps on its own; avoid a busy loop otherwise.
        return 0.0 if self._fallback_since is not None else self._fallback_interval
