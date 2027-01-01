"""What the components ask of the bridge, read off the private bus.

A D-Bus monitor (`BecomeMonitor`) sees every call of `org.bigscreen.Bridge.Interruptions` and its
answer without taking part, whether the real bridge or a stand-in serves it.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any

from dbus_next import Message, MessageType
from dbus_next.aio import MessageBus

INTERFACE = "org.bigscreen.Bridge.Interruptions"
RULES = [f"type='method_call',interface='{INTERFACE}'", "type='method_return'", "type='error'"]


@dataclass
class Call:
    time: float  # `time.time()`, as `replied`
    sender: str
    member: str
    arguments: tuple[Any, ...]
    replied: float | None = None
    error: str | None = None
    answer: Any = None

    @property
    def options(self) -> dict[str, Any] | None:
        """The options of `Begin` or `End`; None for the form without."""
        plain = {"Begin": 2, "End": 1}.get(self.member)
        return json.loads(self.arguments[-1]) if plain and len(self.arguments) > plain else None

    @property
    def id(self) -> str | None:
        """The interruption that `Begin` or `Guard` started, or that `End` names."""
        if self.member == "End":
            return self.arguments[0]
        if self.member not in ("Begin", "Guard") or self.answer is None:
            return None
        return json.loads(self.answer)["interruption_id"] if self.options is not None else self.answer


class BridgeCalls:
    def __init__(self, bus: MessageBus) -> None:
        self.bus = bus  # its own connection: a monitor may send nothing
        self.calls: list[Call] = []
        self._waiting: dict[tuple[str, int], Call] = {}

    async def start(self) -> BridgeCalls:
        self.bus.add_message_handler(self._on_message)
        reply = await self.bus.call(
            Message(
                destination="org.freedesktop.DBus",
                path="/org/freedesktop/DBus",
                interface="org.freedesktop.DBus.Monitoring",
                member="BecomeMonitor",
                signature="asu",
                body=[RULES, 0],
            )
        )
        assert reply.message_type == MessageType.METHOD_RETURN, (reply.error_name, reply.body)
        return self

    def _on_message(self, message: Message) -> bool:
        if message.message_type == MessageType.METHOD_CALL:
            if message.interface == INTERFACE:
                call = Call(time.time(), message.sender, message.member, tuple(message.body))
                self.calls.append(call)
                self._waiting[message.sender, message.serial] = call
            return True  # else dbus-next would answer it, and the bus drops a monitor that sends
        if message.message_type in (MessageType.METHOD_RETURN, MessageType.ERROR):
            call = self._waiting.pop((message.destination, message.reply_serial), None)
            if call is not None:
                call.replied = time.time()
                call.error = message.error_name
                if call.error is None and message.body:
                    call.answer = message.body[0]
        return False

    # --- reading ------------------------------------------------------------------------------

    def named(self, member: str) -> list[Call]:
        return [call for call in self.calls if call.member == member]

    def begun(self, owner: str) -> list[Call]:
        """Every `Begin` and `Guard` of an owner, also the refused ones."""
        return [c for c in self.calls if c.member in ("Begin", "Guard") and c.arguments[0] == owner]

    def ended(self, owner: str) -> list[Call]:
        """Every `End` for an interruption of this owner that the bridge answered with an id."""
        ids = {call.id for call in self.begun(owner)} - {None}
        return [call for call in self.named("End") if call.id in ids]
