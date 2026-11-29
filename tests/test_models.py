"""Parsing and building the contract's models."""

from __future__ import annotations

from typing import Any

import pytest

from steronix import Actor, ActorType, Device, OpenResult, TokenInfo
from steronix.exceptions import SteronixInvalidResponseError

from .conftest import DEVICE, TOKEN_INFO


def test_device_parses_the_dev_answer() -> None:
    d = Device.from_json(DEVICE)
    assert d.last_seen_at is not None
    assert d.last_seen_at.utcoffset() is not None
    assert [r.number for r in d.relays] == [1, 2]
    assert [i.active for i in d.inputs] == [False, False]


def test_device_minimal() -> None:
    d = Device.from_json(
        {
            "id": "x",
            "serial": "310000002",
            "name": "",
            "online": False,
            "relays": [{"number": 1, "allowed": False}],
            "inputs": [{"number": 1}, {"number": 2}],
        }
    )
    assert d.model is None
    assert d.last_seen_at is None
    assert d.relays[0].name is None
    assert d.inputs[0].active is None


def test_unknown_fields_are_ignored() -> None:
    d = Device.from_json({**DEVICE, "somethingNew": {"a": 1}})
    assert d.serial == "310000001"


def test_last_seen_does_not_make_a_change() -> None:
    a = Device.from_json(DEVICE)
    b = Device.from_json({**DEVICE, "lastSeenAt": "2026-11-29T20:00:00Z"})
    assert a == b
    assert a != Device.from_json({**DEVICE, "online": False})


@pytest.mark.parametrize(
    "broken",
    [
        {"online": "yes"},
        {"relays": "1,2"},
        {"relays": [{"number": True, "allowed": True}]},
        {"relays": [{"number": 1}]},
        {"inputs": [{"number": 1, "active": 1}]},
        {"inputs": ["x"]},
        {"name": None},
        {"model": 310},
        {"lastSeenAt": "yesterday"},
        {"lastSeenAt": "2026-11-29T19:17:55"},
    ],
)
def test_device_broken(broken: dict[str, Any]) -> None:
    with pytest.raises(SteronixInvalidResponseError):
        Device.from_json({**DEVICE, **broken})


def test_not_an_object() -> None:
    with pytest.raises(SteronixInvalidResponseError, match="object"):
        Device.from_json([DEVICE])


def test_token_info_broken_relays() -> None:
    with pytest.raises(SteronixInvalidResponseError, match="relays"):
        TokenInfo.from_json({**TOKEN_INFO, "relays": ["1"]})


def test_open_result() -> None:
    r = OpenResult.from_json({"result": "opened", "openNumber": 217, "relay": 1})
    assert r.open_number == 217
    with pytest.raises(SteronixInvalidResponseError):
        OpenResult.from_json({"result": "opened", "relay": 1})


def test_actor_trims_and_drops_empty() -> None:
    a = Actor(ActorType.USER, id=" ", name=" Ivan ", login="ivan@example.com")
    assert a.to_json() == {"type": "user", "name": "Ivan", "login": "ivan@example.com"}


def test_actor_type_from_string() -> None:
    assert Actor("automation").type is ActorType.AUTOMATION  # type: ignore[arg-type]
    with pytest.raises(ValueError):  # noqa: PT011
        Actor("robot")  # type: ignore[arg-type]


def test_actor_too_long() -> None:
    Actor(ActorType.USER, name="x" * 128)
    with pytest.raises(ValueError, match="128"):
        Actor(ActorType.USER, login="x" * 129)
