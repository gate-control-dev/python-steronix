"""Async Python client of the Steronix integrations API (integrations-v1.1.0)."""

from .client import SteronixClient, check_base_url
from .const import API_VERSION, DEFAULT_BASE_URL, MAX_WAIT
from .exceptions import (
    Problem,
    SteronixAuthenticationError,
    SteronixBadRequestError,
    SteronixConnectionError,
    SteronixDeviceOfflineError,
    SteronixError,
    SteronixInvalidResponseError,
    SteronixNoAnswerError,
    SteronixRateLimitError,
    SteronixRelayBlockedError,
    SteronixRelayNotAllowedError,
    SteronixResponseError,
    SteronixUnavailableError,
)
from .models import (
    KIND_HOME_ASSISTANT,
    Actor,
    ActorType,
    Device,
    DeviceResult,
    Input,
    OpenResult,
    Relay,
    TokenInfo,
)
from .watch import DeviceWatcher

__version__ = "0.1.0"

__all__ = [
    "API_VERSION",
    "DEFAULT_BASE_URL",
    "KIND_HOME_ASSISTANT",
    "MAX_WAIT",
    "Actor",
    "ActorType",
    "Device",
    "DeviceResult",
    "DeviceWatcher",
    "Input",
    "OpenResult",
    "Problem",
    "Relay",
    "SteronixAuthenticationError",
    "SteronixBadRequestError",
    "SteronixClient",
    "SteronixConnectionError",
    "SteronixDeviceOfflineError",
    "SteronixError",
    "SteronixInvalidResponseError",
    "SteronixNoAnswerError",
    "SteronixRateLimitError",
    "SteronixRelayBlockedError",
    "SteronixRelayNotAllowedError",
    "SteronixResponseError",
    "SteronixUnavailableError",
    "TokenInfo",
    "__version__",
    "check_base_url",
]
