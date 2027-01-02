import pytest


@pytest.fixture
async def private_bus():
    # Only here: the installer's tests run on a Python that dbus-next does not support.
    from bigscreen_contract.bus import PrivateBus

    async with PrivateBus() as bus:
        yield bus


@pytest.fixture
async def connection(private_bus):
    bus = await private_bus.connect()
    yield bus
    bus.disconnect()


# The installer's tests: fake releases over local HTTPS and a television with a private HOME.
@pytest.fixture(scope="session")
def release_server(tmp_path_factory):
    from tests.fixtures.releases import ReleaseServer

    server = ReleaseServer(tmp_path_factory.mktemp("releases"))
    yield server
    server.close()
