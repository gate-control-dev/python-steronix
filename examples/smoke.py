"""Try a token against a Steronix server: read it, then follow the device.

    STX_TOKEN=stx_... uv run python examples/smoke.py [--base-url URL] [--seconds N] [--open RELAY]

The token is read from the STX_TOKEN environment variable and is never
printed. ``--open`` opens that relay once, after the reads.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import os
import sys
import time

import aiohttp

from steronix import (
    Actor,
    ActorType,
    Device,
    DeviceWatcher,
    SteronixClient,
    SteronixError,
)


def show(device: Device) -> str:
    inputs = ", ".join(
        f"in{i.number}={'?' if i.active is None else int(i.active)}" for i in device.inputs
    )
    relays = ", ".join(
        f"{r.number}:{r.name or '-'}{'' if r.allowed else ' (not allowed)'}" for r in device.relays
    )
    state = "online" if device.online else "offline"
    return f"{device.name} [{device.serial}] {state}; {inputs}; relays {relays}"


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="https://dev.evo-lab.cloud/api/integrations/v1")
    parser.add_argument("--seconds", type=float, default=90)
    parser.add_argument("--open", type=int, choices=(1, 2))
    args = parser.parse_args()
    token = os.environ.get("STX_TOKEN")
    if not token:
        print("Set STX_TOKEN first.", file=sys.stderr)
        return 2

    async with aiohttp.ClientSession() as session:
        client = SteronixClient(session, token, base_url=args.base_url)
        info = await client.get_token()
        print(
            f"token: {info.name!r}, kind {info.kind}, relays {list(info.relays)}, "
            f"expires {info.expires_at or 'never'}"
        )
        result = await client.get_device()
        print(f"device: {show(result.device)}; ETag {result.etag}")

        if args.open:
            actor = Actor(ActorType.USER, name="smoke test", login="python-steronix")
            opened = await client.open_relay(args.open, actor)
            print(f"opened relay {opened.relay}, log event {opened.open_number}")

        print(f"following the device for {args.seconds:.0f} s; change an input to see it")
        start = time.monotonic()
        watcher = DeviceWatcher(client)

        async def follow() -> None:
            async for update in watcher.updates():
                stamp = f"{time.monotonic() - start:6.1f}s"
                if isinstance(update, SteronixError):
                    print(f"{stamp} error: {update!r}")
                else:
                    mode = "long poll" if watcher.long_polling else "fallback"
                    print(f"{stamp} [{mode}] {show(update)}")

        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(follow(), timeout=args.seconds)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
