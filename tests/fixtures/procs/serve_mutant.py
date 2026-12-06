"""Serve a mutant from tests/fixtures/mutants.py on the session bus until SIGTERM.

`serve_mutant.py steal` instead owns org.bigscreen.Ambient allowing replacement and replaces any
owner: a second copy takes the name from the first (what c1.single-instance must catch).
"""

import asyncio
import os
import signal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from dbus_next.aio import MessageBus
from dbus_next.constants import NameFlag

from bigscreen_contract.fakes.ambient import AmbientModel
from bigscreen_contract.fakes.service import ContractInterface, serve
from tests.fixtures import mutants


async def main(name):
    bus = await MessageBus().connect()
    stop = asyncio.Event()
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, stop.set)
    if name == "steal":
        model = AmbientModel()
        await serve(bus, model, name=f"org.bigscreen.Copy.p{os.getpid()}")
        await bus.request_name(model.spec.bus_name, NameFlag.ALLOW_REPLACEMENT | NameFlag.REPLACE_EXISTING)
    else:
        model_class, interface, _, _ = mutants.MUTANTS[name]
        await serve(bus, model_class(), interface_class=interface or ContractInterface)
    await stop.wait()


asyncio.run(main(sys.argv[1]))
