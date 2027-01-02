"""Run the kit's checks against fakes served in this process on a private bus."""

from contextlib import asynccontextmanager

from bigscreen_contract.bus import PrivateBus
from bigscreen_contract.client import Target
from bigscreen_contract.fakes.bridge import FakeBridge
from bigscreen_contract.fakes.screensaver import FakeScreenSaver
from bigscreen_contract.fakes.service import BridgePorts, ContractInterface, serve
from bigscreen_contract.registry import load, run_check

ORIGIN = "http://127.0.0.1:9"


def make(cls, **options):
    """A factory: cls(**options) with the bridge ports, and what only a Glance model takes."""

    def factory(bus):
        from bigscreen_contract.fakes.glance import GlanceModel

        if issubclass(cls, GlanceModel):
            ports = BridgePorts(bus)
            return cls(trusted_origins=(ORIGIN,), interruptions=ports, requests=ports, **options)
        return cls(interruptions=BridgePorts(bus), **options)

    return factory


@asynccontextmanager
async def fake_target(
    factory, *, trusted=ORIGIN, lock=True, bridge=True, peers=True, launcher=None, interface_class=None
):
    async with PrivateBus() as bus:
        kit = await bus.connect()
        service = await bus.connect()
        saver = await bus.connect()  # a connection of its own, as in runtime.py
        screensaver = await FakeScreenSaver(saver).start() if lock else None
        caller = await bus.connect()  # as in runtime.py: what the bridge sends is not from a person
        fake_bridge = await FakeBridge(caller).start() if bridge else None
        model = factory(service)
        served = await serve(service, model, interface_class=interface_class or ContractInterface)
        target = await Target(
            kit,
            model.spec,
            bridge=fake_bridge,
            screensaver=screensaver,
            trusted_origin=trusted,
            peers=bus.connect if peers else None,
            launcher=launcher,
        ).open()
        try:
            yield target, model
        finally:
            target.close()
            await served.close()
            service.disconnect()
            caller.disconnect()
            saver.disconnect()
            kit.disconnect()


async def run(factory, check_id, **options):
    async with fake_target(factory, **options) as (target, _model):
        return await run_check(load()[check_id], target)
