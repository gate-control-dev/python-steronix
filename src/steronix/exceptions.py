"""Errors of the Steronix client, one per answer of the integrations API."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Problem:
    """An RFC 9457 problem body as the API sends it.

    The backend and the edge both send one, except the edge's flood brake,
    whose 429 has no body.
    """

    status: int
    code: str | None = None
    type: str | None = None
    title: str | None = None
    detail: str | None = None
    instance: str | None = None


class SteronixError(Exception):
    """Base class of every error this library raises."""


class SteronixConnectionError(SteronixError):
    """The API could not be reached: network, TLS or timeout."""


class SteronixInvalidResponseError(SteronixError):
    """The API answered with something the contract does not describe."""


class SteronixResponseError(SteronixError):
    """The API answered with an error status.

    ``problem`` is the problem body when there is one. ``retry_after`` is the
    ``Retry-After`` header in seconds, when the answer has it.
    """

    def __init__(
        self,
        status: int,
        problem: Problem | None = None,
        retry_after: float | None = None,
    ) -> None:
        self.status = status
        self.problem = problem
        self.retry_after = retry_after
        detail = problem.detail if problem and problem.detail else None
        code = problem.code if problem and problem.code else None
        text = f"HTTP {status}"
        if code:
            text += f" {code}"
        if detail:
            text += f": {detail}"
        super().__init__(text)

    @property
    def code(self) -> str | None:
        """The problem's ``code``, when the answer has a problem body."""
        return self.problem.code if self.problem else None


class SteronixBadRequestError(SteronixResponseError):
    """400: the request does not match the contract. Nothing was done."""


class SteronixAuthenticationError(SteronixResponseError):
    """401: the token is missing, unknown, expired or revoked, or its grant ended.

    Every case is the same answer. A new token is needed.
    """


class SteronixRelayNotAllowedError(SteronixResponseError):
    """403: the token may not open this relay."""


class SteronixDeviceOfflineError(SteronixResponseError):
    """409 DEVICE_OFFLINE: the device is offline; nothing was sent to it."""


class SteronixRelayBlockedError(SteronixResponseError):
    """409 RELAY_BLOCKED: the schedule or the manual lock holds the relay."""


class SteronixRateLimitError(SteronixResponseError):
    """429: too many requests; nothing was sent to the device.

    It comes from the backend (over a limit of the token or the device, with
    a problem body) or from the edge's flood brake (no body). Both are
    treated alike: wait ``retry_after`` seconds when it is set.
    """


class SteronixUnavailableError(SteronixResponseError):
    """503: integrations are switched off or the token cannot be checked now."""


class SteronixNoAnswerError(SteronixResponseError):
    """504: the open was sent but the device did not answer in time.

    Whether the relay opened is unknown. Do not retry on your own.
    """
