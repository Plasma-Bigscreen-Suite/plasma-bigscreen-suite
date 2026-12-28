"""Home Assistant as the bridge sees it: a WebSocket client on `/ws` with the bridge's token.

Not Home Assistant: it sends commands, keeps the latest state frame and every event frame, and
answers `glance_request` events the way contracts.md section 7 describes (camera sources, best
first, pointing at the fake camera server), with a `glance_show` or `glance_open` of its own. A choice made
on a card is redeemed once, as section 7 says, and written down; nothing is played.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
import uuid
from collections.abc import Callable
from typing import Any

import aiohttp

from .references import references


class BridgeRefused(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code


class FakeHomeAssistant:
    def __init__(self, port: int, token: str) -> None:
        self.url = f"http://127.0.0.1:{port}"
        self.token = token
        self.snapshot: dict[str, Any] = {}
        self.events: list[dict[str, Any]] = []
        self.answered: list[dict[str, Any]] = []  # glance_request events and what was sent back
        self.now = 1000.0  # its clock, for the references; a test moves it
        self.references = references(lambda: self.now)
        self.chosen: list[tuple[str | None, str | None]] = []  # what was chosen, or why it was refused
        self.camera_origin: str | None = None
        self.session: aiohttp.ClientSession | None = None
        self.socket: aiohttp.ClientWebSocketResponse | None = None
        self._pending: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._reader: asyncio.Task[None] | None = None
        self._changed = asyncio.Event()

    async def connect(self, timeout: float = 30.0) -> FakeHomeAssistant:
        self.session = self.session or aiohttp.ClientSession()
        deadline = time.monotonic() + timeout
        while True:
            try:
                self.socket = await self.session.ws_connect(
                    self.url + "/ws", headers={"Authorization": f"Bearer {self.token}"}
                )
                break
            except aiohttp.ClientError:
                if time.monotonic() > deadline:
                    raise
                await asyncio.sleep(0.2)
        first = await self.socket.receive_json(timeout=10)
        assert first.get("type") == "state", first
        self.snapshot = first
        self._reader = asyncio.create_task(self._read())
        return self

    async def health(self) -> dict[str, Any]:
        assert self.session is not None
        async with self.session.get(self.url + "/health") as response:
            return await response.json()

    async def _read(self) -> None:
        assert self.socket is not None
        async for message in self.socket:
            if message.type != aiohttp.WSMsgType.TEXT:
                break
            frame = message.json()
            kind = frame.get("type")
            if kind == "state":
                self.snapshot = frame
            elif kind == "event":
                self.events.append(frame)
                if frame.get("event") == "glance_request":
                    asyncio.get_running_loop().create_task(self._answer(frame["data"]))
            elif kind == "result" and frame.get("id") in self._pending:
                self._pending.pop(frame["id"]).set_result(frame)
            self._changed.set()

    async def command(self, name: str, **arguments: Any) -> dict[str, Any]:
        """Send one command; its result, or BridgeRefused with the code."""
        assert self.socket is not None
        request_id = str(uuid.uuid4())
        future = asyncio.get_running_loop().create_future()
        self._pending[request_id] = future
        await self.socket.send_json({"id": request_id, "command": name, **arguments})
        reply = await asyncio.wait_for(future, 15)
        if not reply["ok"]:
            raise BridgeRefused(reply["error"]["code"], reply["error"]["message"])
        return reply["result"]

    async def until(self, probe: Callable[[], Any], timeout: float = 10.0, what: str = "") -> Any:
        """Wait until `probe()` is true, re-checking at every frame; its value."""
        deadline = time.monotonic() + timeout
        while True:
            value = probe()
            if value:
                return value
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise AssertionError(f"timed out waiting for {what or probe}; last state: {self.snapshot}")
            self._changed.clear()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._changed.wait(), min(remaining, 0.5))

    def named(self, event: str) -> list[dict[str, Any]]:
        return [frame["data"] for frame in self.events if frame.get("event") == event]

    def component(self, name: str) -> dict[str, Any] | None:
        return (self.snapshot.get("components") or {}).get(name)

    def sources(self, entity: str) -> list[dict[str, str]]:
        """Camera sources as section 7 orders them, best first, signed like Home Assistant's."""
        assert self.camera_origin is not None, "no camera server"
        signature = f"authSig=sig-{uuid.uuid4().hex}"
        return [
            {"kind": "mjpeg", "url": f"{self.camera_origin}/api/camera_proxy_stream/{entity}?{signature}"},
            {"kind": "snapshot", "url": f"{self.camera_origin}/api/camera_proxy/{entity}?{signature}"},
        ]

    async def _answer(self, data: dict[str, Any]) -> None:
        """Resolve a camera request made on the television, or redeem a choice, as the integration does."""
        command, arguments = data["command"], dict(data["arguments"])
        if command == "select":
            self.chosen.append(self._redeem(arguments["ref"]))
            return
        if command == "show":
            content = dict(arguments["content"])
            content["sources"] = self.sources(content["entity"])
            arguments["content"] = content
        else:
            params = dict(arguments.get("params") or {})
            if "cameras" in params:
                params["cameras"] = [{**c, "sources": self.sources(c["entity"])} for c in params["cameras"]]
            else:
                params["sources"] = self.sources(params["entity"])
            arguments["params"] = params
        try:
            result: Any = await self.command(f"glance_{command}", **arguments)
        except BridgeRefused as error:
            result = error
        self.answered.append({"request": data, "sent": arguments, "result": result})

    def look_up(self, *titles: str) -> list[str]:
        """A search with these results: a reference for each, in order. It retires those of the last one."""
        return self.references.issue("this television", "a user", titles)[1]

    def _redeem(self, ref: str) -> tuple[str | None, str | None]:
        try:
            return self.references.redeem(ref, "this television", None, from_tv=True), None
        except Exception as error:  # the integration's Refused or ours: both have the code
            return None, error.code  # type: ignore[attr-defined]

    async def close(self) -> None:
        if self.socket is not None:
            await self.socket.close()
        if self._reader is not None:
            with contextlib.suppress(Exception):
                await self._reader
        if self.session is not None:
            await self.session.close()
