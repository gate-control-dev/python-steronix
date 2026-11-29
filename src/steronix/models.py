"""Typed models of the integrations API (integrations-v1.1.0).

Parsing is strict about the fields the contract requires and lenient about
fields it does not know, so a later minor version of the API still parses.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

from .const import ACTOR_FIELD_MAX
from .exceptions import SteronixInvalidResponseError

#: The kind of a Home Assistant token.
KIND_HOME_ASSISTANT = "home_assistant"


class ActorType(StrEnum):
    """Who pressed the button, as the integration knows it."""

    USER = "user"
    AUTOMATION = "automation"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class Actor:
    """The actor an open reports; the location's log shows it as reported.

    Strings are trimmed; an empty one is left out. Longer than 128
    characters after trimming raises ``ValueError``, as the server would
    refuse it with 400.
    """

    type: ActorType
    id: str | None = None
    name: str | None = None
    login: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.type, ActorType):
            object.__setattr__(self, "type", ActorType(self.type))
        for attr in ("id", "name", "login"):
            value = getattr(self, attr)
            if value is None:
                continue
            value = value.strip()
            if len(value) > ACTOR_FIELD_MAX:
                raise ValueError(f"actor {attr} is longer than {ACTOR_FIELD_MAX} characters")
            object.__setattr__(self, attr, value or None)

    @classmethod
    def automation(cls) -> Actor:
        """The actor of an open no user started."""
        return cls(ActorType.AUTOMATION)

    def to_json(self) -> dict[str, str]:
        """The actor as the request body carries it."""
        body = {"type": self.type.value}
        for attr in ("id", "name", "login"):
            value = getattr(self, attr)
            if value is not None:
                body[attr] = value
        return body


@dataclass(frozen=True, slots=True)
class TokenInfo:
    """What a token may do (``GET /token``)."""

    id: str
    name: str
    kind: str
    device_id: str
    relays: tuple[int, ...]
    expires_at: datetime | None = None

    @classmethod
    def from_json(cls, data: object) -> TokenInfo:
        obj = _object(data, "token")
        return cls(
            id=_str(obj, "id"),
            name=_str(obj, "name"),
            kind=_str(obj, "kind"),
            device_id=_str(obj, "deviceId"),
            relays=tuple(_int_item(v, "relays") for v in _list(obj, "relays")),
            expires_at=_opt_datetime(obj, "expiresAt"),
        )


@dataclass(frozen=True, slots=True)
class Relay:
    """A relay of the device; ``allowed`` says whether the token may open it."""

    number: int
    allowed: bool
    name: str | None = None

    @classmethod
    def from_json(cls, data: object) -> Relay:
        obj = _object(data, "relay")
        return cls(
            number=_int(obj, "number"),
            allowed=_bool(obj, "allowed"),
            name=_opt_str(obj, "name"),
        )


@dataclass(frozen=True, slots=True)
class Input:
    """An input of the device.

    ``active`` is ``True`` when the device reports the input active (a closed
    contact), ``None`` until the device has reported it. ``name`` is the
    portal's name, ``None`` without one.
    """

    number: int
    name: str | None = None
    active: bool | None = None

    @classmethod
    def from_json(cls, data: object) -> Input:
        obj = _object(data, "input")
        return cls(
            number=_int(obj, "number"),
            name=_opt_str(obj, "name"),
            active=_opt_bool(obj, "active"),
        )


@dataclass(frozen=True, slots=True)
class Device:
    """The device a token is for (``GET /device``)."""

    id: str
    serial: str
    name: str
    online: bool
    relays: tuple[Relay, ...]
    inputs: tuple[Input, ...]
    model: str | None = None
    model_name: str | None = None
    firmware_version: str | None = None
    #: When the device was last heard from. Not part of the ETag: a change of
    #: only this field does not end a wait.
    last_seen_at: datetime | None = field(default=None, compare=False)

    @classmethod
    def from_json(cls, data: object) -> Device:
        obj = _object(data, "device")
        return cls(
            id=_str(obj, "id"),
            serial=_str(obj, "serial"),
            name=_str(obj, "name"),
            online=_bool(obj, "online"),
            relays=tuple(Relay.from_json(v) for v in _list(obj, "relays")),
            inputs=tuple(Input.from_json(v) for v in _list(obj, "inputs")),
            model=_opt_str(obj, "model"),
            model_name=_opt_str(obj, "modelName"),
            firmware_version=_opt_str(obj, "firmwareVersion"),
            last_seen_at=_opt_datetime(obj, "lastSeenAt"),
        )

    def relay(self, number: int) -> Relay | None:
        """The relay with this number, if the device lists it."""
        return next((r for r in self.relays if r.number == number), None)

    def input(self, number: int) -> Input | None:
        """The input with this number, if the device lists it."""
        return next((i for i in self.inputs if i.number == number), None)


@dataclass(frozen=True, slots=True)
class DeviceResult:
    """A device read, with the ``ETag`` to wait for its next change."""

    device: Device
    etag: str | None


@dataclass(frozen=True, slots=True)
class OpenResult:
    """The relay opened. ``open_number`` is the event's number in the log."""

    relay: int
    open_number: int
    result: str = "opened"

    @classmethod
    def from_json(cls, data: object) -> OpenResult:
        obj = _object(data, "open result")
        return cls(
            relay=_int(obj, "relay"),
            open_number=_int(obj, "openNumber"),
            result=_str(obj, "result"),
        )


# --- parsing helpers ---------------------------------------------------------


def _object(data: object, what: str) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise SteronixInvalidResponseError(f"{what} is not a JSON object")
    return data


def _missing(key: str) -> SteronixInvalidResponseError:
    return SteronixInvalidResponseError(f"field {key!r} is missing or has the wrong type")


def _str(obj: dict[str, Any], key: str) -> str:
    value = obj.get(key)
    if not isinstance(value, str):
        raise _missing(key)
    return value


def _opt_str(obj: dict[str, Any], key: str) -> str | None:
    value = obj.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise _missing(key)
    return value


def _bool(obj: dict[str, Any], key: str) -> bool:
    value = obj.get(key)
    if not isinstance(value, bool):
        raise _missing(key)
    return value


def _opt_bool(obj: dict[str, Any], key: str) -> bool | None:
    value = obj.get(key)
    if value is None:
        return None
    if not isinstance(value, bool):
        raise _missing(key)
    return value


def _int(obj: dict[str, Any], key: str) -> int:
    return _int_item(obj.get(key), key)


def _int_item(value: object, key: str) -> int:
    # bool is an int in Python; the contract never means one.
    if not isinstance(value, int) or isinstance(value, bool):
        raise _missing(key)
    return value


def _list(obj: dict[str, Any], key: str) -> list[Any]:
    value = obj.get(key)
    if not isinstance(value, list):
        raise _missing(key)
    return value


def _opt_datetime(obj: dict[str, Any], key: str) -> datetime | None:
    value = _opt_str(obj, key)
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as err:
        raise _missing(key) from err
    if parsed.tzinfo is None:
        raise _missing(key)
    return parsed
