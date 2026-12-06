import json

from dbus_next import Message, MessageType


async def execute(bus, component, request, destination=None):
    reply = await bus.call(
        Message(
            destination=destination or component.bus_name,
            path=component.path,
            interface=component.interface,
            member="Execute",
            signature="s",
            body=[json.dumps(request)],
        )
    )
    assert reply.message_type == MessageType.METHOD_RETURN, reply.body
    return json.loads(reply.body[0])


async def dbus_call(bus, destination, path, interface, member, signature="", body=()):
    return await bus.call(
        Message(
            destination=destination,
            path=path,
            interface=interface,
            member=member,
            signature=signature,
            body=list(body),
        )
    )


async def get_property(bus, destination, path, interface, name):
    reply = await dbus_call(
        bus, destination, path, "org.freedesktop.DBus.Properties", "Get", "ss", [interface, name]
    )
    assert reply.message_type == MessageType.METHOD_RETURN, reply.body
    return reply.body[0].value


async def watch(bus, path, interface=None):
    """Records signals from `path` as (member, body) tuples."""
    seen = []
    rule = f"type='signal',path='{path}'"
    await dbus_call(
        bus, "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "AddMatch", "s", [rule]
    )

    def handler(message):
        right = interface is None or message.interface == interface
        if message.message_type == MessageType.SIGNAL and message.path == path and right:
            seen.append((message.member, message.body))

    bus.add_message_handler(handler)
    return seen
