import pytest

from bigscreen_contract.bus import PrivateBus


@pytest.fixture
async def private_bus():
    async with PrivateBus() as bus:
        yield bus


@pytest.fixture
async def connection(private_bus):
    bus = await private_bus.connect()
    yield bus
    bus.disconnect()
