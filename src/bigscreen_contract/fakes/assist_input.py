"""The fake Assist's side of section 4, "Input from Couchloom Cast": one turn over a passed socket.

No I/O: it is given `send` and `close`, and `input_service.py` is the D-Bus adapter. A turn hears
nothing: after `end`, or for text, it answers with a fixed text.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .. import assist_input as contract
from .model import ComponentModel, Refusal

ANSWER_AFTER = 0.1  # seconds a turn is processed before its result
HEARD = "what was said"
ANSWER = "Fake answer"


@dataclass
class RemoteTurn:
    request: dict[str, Any]
    send: Callable[[dict[str, Any]], None]
    close: Callable[[], None]
    listening: bool
    received: int = 0  # bytes of audio taken in
    timer: int | None = None

    @property
    def shown(self) -> bool:
        return self.request["destination"] == "tv"


class RemoteInput(ComponentModel):
    """Mixed into AssistModel, which has `session`, `home_assistant` and `_end`."""

    session: str
    home_assistant: bool
    remote: RemoteTurn | None = None

    @property
    def origin(self) -> str:
        return self.remote.request["label"] if self.remote is not None and self.remote.shown else ""

    def remote_input(self) -> dict[str, Any]:
        possible = self.home_assistant and not self.locked
        return {
            "protocol": 1,
            "audio": possible,
            "text": possible,
            "busy": self.remote is not None or self.session != "idle",
            "destinations": list(contract.DESTINATIONS),
            "live_transcription": False,
            "listen_timeout": 15,
            "max_hold": 30,
            "reply_window": 30,
            "conversation_window": 300,
            "max_text": contract.MAX_TEXT,
        }

    def check_open(self, request: dict[str, Any], trusted: bool) -> None:
        """Refuse in the order of the contract."""
        problem = contract.open_problem(request)
        if problem:
            raise Refusal("invalid_request", problem)
        if not trusted:
            raise Refusal("untrusted", f"only the owner of {contract.CALLER} may open a turn")
        if self.locked:
            raise Refusal("locked", "the session is locked")
        if self.remote_input()["busy"]:
            raise Refusal("busy", "another turn is running")
        if not self.home_assistant:
            raise Refusal("unavailable", "no Home Assistant")

    def open_remote(
        self, request: dict[str, Any], send: Callable[[dict[str, Any]], None], close: Callable[[], None]
    ) -> dict[str, Any]:
        """Start the turn of a request `check_open` accepted."""
        audio = request["input"] == "audio"
        self.remote = RemoteTurn(request, send, close, listening=audio)
        self._show("listening" if audio else "processing")
        if not audio:
            self._answer_soon()
        self.changed()
        return {"state": "listening" if audio else "processing"}

    def _show(self, state: str) -> None:
        if self.remote is not None and self.remote.shown:
            self.session = state

    def _answer_soon(self) -> None:
        self.remote.timer = self.schedule(ANSWER_AFTER, self._answer)  # type: ignore[union-attr]

    def _answer(self) -> None:
        turn = self.remote
        assert turn is not None  # finish_remote cancels the timer
        heard = turn.request.get("text", HEARD)
        if turn.request["input"] == "audio":
            turn.send({"type": "transcript", "text": heard, "final": True})
        self.finish_remote(
            {
                "type": "result",
                "transcript": heard,
                "response": ANSWER,
                "action": False,
                "follow_up": False,
                "conversation_id": turn.request.get("conversation_id") or "fake-conversation",
                "spoken": "tv" if turn.shown else "none",
            },
            "done",
        )

    def remote_frame(self, kind: int, payload: Any) -> None:
        turn = self.remote
        if turn is None:
            return  # it ended while the frame was on its way
        if kind == contract.AUDIO:
            turn.received += len(payload) if turn.listening else 0
        elif payload == {"type": "end"}:
            if not turn.listening:
                return
            turn.listening = False
            turn.send({"type": "state", "state": "processing"})
            self._show("processing")
            self._answer_soon()
            self.changed()
        elif payload == {"type": "cancel"}:
            self.finish_remote({"type": "cancelled", "reason": "caller"}, "cancelled")
        else:
            raise contract.BadFrame("an object Assist does not know")

    def remote_closed(self, broken: bool = False) -> None:
        """Cast's end closed (or broke the frame rules): cancelled, unless the request was sent."""
        if self.remote is not None and (broken or self.remote.listening):
            self.finish_remote({"type": "cancelled", "reason": "caller"}, "cancelled")

    def finish_remote(self, last: dict[str, Any], outcome: str) -> None:
        turn, self.remote = self.remote, None
        if turn is None:
            return
        if turn.timer is not None:
            self.cancel(turn.timer)
        if turn.shown:
            self._end(outcome)  # type: ignore[attr-defined]
        turn.send(last)
        turn.close()
        self.changed()

    # --- what the television does to a phone's turn ----------------------------------------------

    async def _dispatch(self, request: dict[str, Any]) -> dict[str, Any]:
        turn = self.remote
        result = await super()._dispatch(request)
        # Not one that began while the cancelled turn gave the sound back.
        if request["command"] == "cancel" and self.remote is turn:
            self.finish_remote({"type": "cancelled", "reason": "tv"}, "cancelled")
        return result

    def set_locked(self, locked: bool) -> None:
        super().set_locked(locked)
        if locked:
            self.finish_remote({"type": "cancelled", "reason": "locked"}, "cancelled")

    def reset(self) -> None:
        self.finish_remote({"type": "cancelled", "reason": "shutdown"}, "cancelled")
        super().reset()
