"""The D-Bus adapter of `assist_input.RemoteInput`: org.bigscreen.Assist.Input (section 4)."""

from __future__ import annotations

import asyncio
import contextlib
import socket
from contextvars import ContextVar

from dbus_next import Message, MessageType
from dbus_next.aio import MessageBus
from dbus_next.service import ServiceInterface, method

from .. import assist_input as contract
from ..launch import name_owner
from .assist_input import RemoteInput
from .model import Refusal, envelope, parse_request

_SENDER: ContextVar[str] = ContextVar("sender", default="")


class InputInterface(ServiceInterface):
    """org.bigscreen.Assist.Input."""

    def __init__(self, model: RemoteInput, bus: MessageBus) -> None:
        super().__init__(contract.INTERFACE)
        self.model = model
        self.bus = bus
        self.tasks: set[asyncio.Task] = set()
        bus.add_message_handler(self._sender)

    @staticmethod
    def _sender(message: Message) -> None:
        if message.message_type == MessageType.METHOD_CALL and message.interface == contract.INTERFACE:
            _SENDER.set(message.sender)  # the task that carries it out copies this

    @method()
    async def Open(self, request: "s", stream: "h") -> "s":
        caller = _SENDER.get()
        end = socket.socket(fileno=stream)
        request_id = ""
        try:
            request_id, body = parse_request(request)
            fields = {key: value for key, value in body.items() if key != "id"}
            trusted = await name_owner(self.bus, contract.CALLER) == caller
            self.model.check_open(fields, trusted)
        except Refusal as refusal:
            end.close()
            return envelope(request_id, error=refusal)
        reader, writer = await asyncio.open_connection(sock=end)
        result = self.model.open_remote(
            fields, lambda value: writer.write(contract.json_frame(value)), writer.close
        )
        task = asyncio.ensure_future(self._read(reader, writer))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return envelope(request_id, result)

    async def _read(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        frames = contract.Frames()
        broken = False
        with contextlib.suppress(ConnectionError):
            while data := await reader.read(4096):
                try:
                    for kind, payload in frames.feed(data):
                        self.model.remote_frame(kind, payload)
                except contract.BadFrame:
                    broken = True
                    break
        self.model.remote_closed(broken)
        writer.close()

    def close(self) -> None:
        self.bus.remove_message_handler(self._sender)
        for task in self.tasks:
            task.cancel()
