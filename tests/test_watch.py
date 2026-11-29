"""DeviceWatcher: long polling, the fallback and how it reports failures."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, cast

import pytest

from steronix import (
    Device,
    DeviceResult,
    DeviceWatcher,
    SteronixAuthenticationError,
    SteronixClient,
    SteronixConnectionError,
    SteronixError,
    SteronixRateLimitError,
    SteronixResponseError,
)

from .conftest import DEVICE

ONLINE = Device.from_json(DEVICE)
OFFLINE = Device.from_json({**DEVICE, "online": False})
NO_CHANGE = None


@dataclass
class Script:
    """A client whose answers a test lists in order; it records the calls."""

    answers: list[Any]
    calls: list[str] = field(default_factory=list)

    def _next(self) -> Any:
        answer = self.answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    async def get_device(self) -> DeviceResult:
        self.calls.append("get")
        return cast(DeviceResult, self._next())

    async def wait_for_change(self, etag: str, *, wait: int = 30) -> DeviceResult | None:
        self.calls.append(f"wait {etag} {wait}")
        return cast(DeviceResult | None, self._next())


class Clock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds

    def __call__(self) -> float:
        return self.now


def watcher(script: Script, clock: Clock, **kwargs: Any) -> DeviceWatcher:
    return DeviceWatcher(
        cast(SteronixClient, script),
        sleep=clock.sleep,
        clock=clock,
        fallback_interval=10,
        long_poll_retry=60,
        **kwargs,
    )


async def take(it: AsyncIterator[Device | SteronixError], n: int) -> list[Any]:
    out = []
    async for item in it:
        out.append(item)
        if len(out) == n:
            break
    return out


async def collect(it: AsyncIterator[Device | SteronixError], out: list[Any]) -> None:
    async for item in it:
        out.append(item)


async def test_reads_then_long_polls() -> None:
    script = Script(
        [
            DeviceResult(ONLINE, '"1"'),
            NO_CHANGE,
            DeviceResult(OFFLINE, '"2"'),
            DeviceResult(ONLINE, '"3"'),
        ]
    )
    clock = Clock()
    got = await take(watcher(script, clock).updates(), 3)
    assert got == [ONLINE, OFFLINE, ONLINE]
    assert script.calls == ["get", 'wait "1" 30', 'wait "1" 30', 'wait "2" 30']
    assert clock.sleeps == []  # long polling asks again at once


async def test_same_state_is_not_yielded_twice() -> None:
    script = Script(
        [DeviceResult(ONLINE, '"1"'), DeviceResult(ONLINE, '"1b"'), DeviceResult(OFFLINE, '"2"')]
    )
    w = watcher(script, Clock())
    assert await take(w.updates(), 2) == [ONLINE, OFFLINE]
    assert w.device == OFFLINE


async def test_failure_then_fallback_then_long_poll_again() -> None:
    down = SteronixConnectionError("down")
    script = Script(
        [
            DeviceResult(ONLINE, '"1"'),
            down,  # long poll fails: fallback
            DeviceResult(ONLINE, '"1"'),  # fallback read: news after a failure
            DeviceResult(OFFLINE, '"2"'),  # fallback read
            DeviceResult(OFFLINE, '"2"'),  # fallback read, no change
            DeviceResult(OFFLINE, '"2"'),  # ...
            DeviceResult(OFFLINE, '"2"'),
            DeviceResult(OFFLINE, '"2"'),
            DeviceResult(ONLINE, '"3"'),  # long polling again after 60 s
        ]
    )
    clock = Clock()
    w = watcher(script, clock)
    got = await take(w.updates(), 5)
    assert got == [ONLINE, down, ONLINE, OFFLINE, ONLINE]
    assert script.calls[:3] == ["get", 'wait "1" 30', "get"]
    assert script.calls[-1] == 'wait "2" 30'
    assert w.long_polling
    assert clock.sleeps == [0.0, 10, 10, 10, 10, 10, 10]


async def test_rate_limit_waits_as_told_and_stays_on_long_polling() -> None:
    limited = SteronixRateLimitError(429, retry_after=7)
    script = Script([DeviceResult(ONLINE, '"1"'), limited, NO_CHANGE, DeviceResult(OFFLINE, '"2"')])
    clock = Clock()
    w = watcher(script, clock)
    got = await take(w.updates(), 4)
    # After the failure the next answer, a 304, still says the device is back.
    assert got == [ONLINE, limited, ONLINE, OFFLINE]
    assert clock.sleeps == [7]
    assert w.long_polling


async def test_rate_limit_without_retry_after() -> None:
    limited = SteronixRateLimitError(429)
    script = Script([DeviceResult(ONLINE, '"1"'), limited, DeviceResult(OFFLINE, '"2"')])
    clock = Clock()
    await take(watcher(script, clock).updates(), 3)
    assert clock.sleeps == [10]


async def test_auth_error_ends_the_watch() -> None:
    script = Script([DeviceResult(ONLINE, '"1"'), SteronixAuthenticationError(401)])
    got: list[Any] = []
    with pytest.raises(SteronixAuthenticationError):
        await collect(watcher(script, Clock()).updates(), got)
    assert got == [ONLINE]


async def test_auth_error_on_the_first_read() -> None:
    script = Script([SteronixAuthenticationError(401)])
    with pytest.raises(SteronixAuthenticationError):
        await take(watcher(script, Clock()).updates(), 1)


async def test_auth_error_on_the_fallback() -> None:
    script = Script(
        [DeviceResult(ONLINE, '"1"'), SteronixResponseError(502), SteronixAuthenticationError(401)]
    )
    got: list[Any] = []
    with pytest.raises(SteronixAuthenticationError):
        await collect(watcher(script, Clock()).updates(), got)
    assert got[0] == ONLINE
    assert isinstance(got[1], SteronixResponseError)


async def test_first_read_fails_then_works() -> None:
    down = SteronixConnectionError("down")
    script = Script([down, DeviceResult(ONLINE, '"1"')])
    clock = Clock()
    assert await take(watcher(script, clock).updates(), 2) == [down, ONLINE]
    assert clock.sleeps == [10]


async def test_no_etag_polls() -> None:
    script = Script([DeviceResult(ONLINE, None), DeviceResult(OFFLINE, None)])
    clock = Clock()
    assert await take(watcher(script, clock).updates(), 2) == [ONLINE, OFFLINE]
    assert script.calls == ["get", "get"]
    assert clock.sleeps == [10]


@pytest.mark.parametrize("kwargs", [{"wait": 0}, {"wait": 31}, {"fallback_interval": 0}], ids=str)
def test_bad_settings(kwargs: dict[str, Any]) -> None:
    with pytest.raises(ValueError):  # noqa: PT011
        DeviceWatcher(cast(SteronixClient, Script([])), **kwargs)
