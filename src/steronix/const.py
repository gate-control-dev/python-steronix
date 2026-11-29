"""Constants of the Steronix integrations API (integrations-v1.1.0)."""

from typing import Final

#: The production base URL of the integrations API.
DEFAULT_BASE_URL: Final = "https://evo-lab.cloud/api/integrations/v1"

#: The contract version this library is written against.
API_VERSION: Final = "1.1.0"

#: The longest a ``GET /device`` may wait for a change, in seconds.
MAX_WAIT: Final = 30

#: How long a plain request may take, in seconds.
DEFAULT_REQUEST_TIMEOUT: Final = 15.0

#: An open waits for the device's answer up to 10 s on the server; the
#: client allows that plus the way there and back.
OPEN_TIMEOUT: Final = 25.0

#: The longest string the server takes in an actor field.
ACTOR_FIELD_MAX: Final = 128

#: Relays a Steronix device has.
RELAYS: Final = (1, 2)
