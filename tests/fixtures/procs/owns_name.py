"""Owns the bus name given as the first argument until SIGTERM; a second copy exits 3."""

import asyncio
import signal
import sys

from dbus_next.aio import MessageBus
from dbus_next.constants import NameFlag, RequestNameReply


async def main():
    bus = await MessageBus().connect()
    reply = await bus.request_name(sys.argv[1], NameFlag.DO_NOT_QUEUE)
    if reply != RequestNameReply.PRIMARY_OWNER:
        print("the name is taken", file=sys.stderr)
        sys.exit(3)
    print("owning", sys.argv[1], file=sys.stderr, flush=True)
    stop = asyncio.Event()
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, stop.set)
    await stop.wait()


asyncio.run(main())
