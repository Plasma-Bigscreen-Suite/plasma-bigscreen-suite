"""Home Assistant's camera proxy as Glance reaches it: a JPEG and an MJPEG stream on 127.0.0.1.

Both need the `authSig` query parameter, like Home Assistant's signed paths; every request is
recorded. `fail(mode)` makes the stream answer 401 or close at once, to test the fallback.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
from dataclasses import dataclass

from aiohttp import web

# A 1x1 grey JPEG.
JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP////////////////////////////////////////////////"
    "//////////////////////////////////////////////////////////////////////wgALCAABAAEBAREA/8QA"
    "FBABAAAAAAAAAAAAAAAAAAAAAP/aAAgBAQABPxA="
)


@dataclass(frozen=True)
class Seen:
    path: str
    signed: bool


class CameraServer:
    def __init__(self) -> None:
        self.requests: list[Seen] = []
        self.mode: str | None = None
        self.port = 0
        self._runner: web.AppRunner | None = None

    @property
    def origin(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def fail(self, mode: str | None) -> None:
        self.mode = mode

    async def start(self) -> CameraServer:
        app = web.Application()
        app.router.add_get("/api/camera_proxy/{entity}", self._snapshot)
        app.router.add_get("/api/camera_proxy_stream/{entity}", self._stream)
        self._runner = web.AppRunner(app)
        await self._runner.setup()
        site = web.TCPSite(self._runner, "127.0.0.1", 0)
        await site.start()
        self.port = site._server.sockets[0].getsockname()[1]  # type: ignore[union-attr]
        return self

    def _seen(self, request: web.Request) -> bool:
        signed = bool(request.query.get("authSig"))
        self.requests.append(Seen(request.path, signed))
        return signed

    async def _snapshot(self, request: web.Request) -> web.StreamResponse:
        if not self._seen(request):
            raise web.HTTPUnauthorized()
        return web.Response(body=JPEG, content_type="image/jpeg")

    async def _stream(self, request: web.Request) -> web.StreamResponse:
        if not self._seen(request) or self.mode == "401":
            raise web.HTTPUnauthorized()
        if self.mode == "close":
            raise web.HTTPServiceUnavailable()
        response = web.StreamResponse(headers={"Content-Type": "multipart/x-mixed-replace; boundary=frame"})
        await response.prepare(request)
        with contextlib.suppress(ConnectionError, asyncio.CancelledError):
            for _ in range(600):
                await response.write(
                    b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                    + str(len(JPEG)).encode()
                    + b"\r\n\r\n"
                    + JPEG
                    + b"\r\n"
                )
                await asyncio.sleep(0.5)
        return response

    async def close(self) -> None:
        if self._runner is not None:
            await self._runner.cleanup()
