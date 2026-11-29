"""The library against the pinned contract, contract/openapi.1.1.0.yaml."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from multidict import CIMultiDict, CIMultiDictProxy

from steronix import API_VERSION, ActorType, Device, Input, OpenResult, Relay, TokenInfo
from steronix.client import _IDEMPOTENCY_KEY, _error
from steronix.exceptions import SteronixInvalidResponseError, SteronixResponseError

CONTRACT = Path(__file__).parent.parent / "contract" / "openapi.1.1.0.yaml"


@pytest.fixture(scope="module")
def spec() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(CONTRACT.read_text())
    return data


def schema(spec: dict[str, Any], name: str) -> dict[str, Any]:
    result: dict[str, Any] = spec["components"]["schemas"][name]
    return result


def test_version(spec: dict[str, Any]) -> None:
    assert spec["info"]["version"] == API_VERSION


@pytest.mark.parametrize(
    ("name", "model", "sample"),
    [
        (
            "Device",
            Device,
            {
                "id": "x",
                "serial": "s",
                "name": "n",
                "online": True,
                "relays": [],
                "inputs": [],
            },
        ),
        (
            "TokenInfo",
            TokenInfo,
            {"id": "x", "name": "n", "kind": "home_assistant", "deviceId": "d", "relays": [1]},
        ),
        ("Relay", Relay, {"number": 1, "allowed": True}),
        ("Input", Input, {"number": 1}),
        ("OpenResult", OpenResult, {"result": "opened", "openNumber": 1, "relay": 1}),
    ],
)
def test_required_fields_are_exactly_the_contracts(
    spec: dict[str, Any], name: str, model: Any, sample: dict[str, Any]
) -> None:
    required = set(schema(spec, name).get("required", []))
    # The sample holds exactly the contract's required fields, and parses.
    assert set(sample) == required
    model.from_json(sample)
    # Without any one of them it does not parse.
    for key in required:
        with pytest.raises(SteronixInvalidResponseError):
            model.from_json({k: v for k, v in sample.items() if k != key})


def test_every_problem_code_has_its_error(spec: dict[str, Any]) -> None:
    schemas = spec["components"]["schemas"]
    seen = set()
    for name, s in schemas.items():
        if not name.startswith("Problems."):
            continue
        (code,) = s["properties"]["code"]["enum"]
        statuses = {
            int(status)
            for path in spec["paths"].values()
            for op in path.values()
            for status, resp in op["responses"].items()
            if name in str(resp)
        }
        for status in statuses:
            body = f'{{"code": "{code}", "status": {status}}}'.encode()
            err = _error(status, CIMultiDictProxy(CIMultiDict()), body)
            assert type(err) is not SteronixResponseError, (name, status)
            seen.add(code)
    assert seen == {
        "VALIDATION_ERROR",
        "UNAUTHORIZED",
        "RELAY_NOT_ALLOWED",
        "DEVICE_OFFLINE",
        "RELAY_BLOCKED",
        "TOO_MANY_REQUESTS",
        "SERVICE_UNAVAILABLE",
        "NO_ANSWER",
    }


def test_idempotency_key_pattern_is_the_contracts(spec: dict[str, Any]) -> None:
    params = spec["paths"]["/relays/{relay}/open"]["post"]["parameters"]
    (key,) = [p for p in params if p["name"] == "Idempotency-Key"]
    assert key["schema"]["pattern"] == _IDEMPOTENCY_KEY.pattern


def test_actor_types_are_the_contracts(spec: dict[str, Any]) -> None:
    assert set(schema(spec, "ActorType")["enum"]) == {t.value for t in ActorType}
