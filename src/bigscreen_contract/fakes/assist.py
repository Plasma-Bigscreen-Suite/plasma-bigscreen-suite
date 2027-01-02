"""The reference Assist (contracts.md sections 4 and 9), without audio or Home Assistant."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .. import spec
from .assist_input import RemoteInput
from .model import Refusal

# The order a session walks through with `step()`.
WALK = {"wake": "listening", "listening": "processing", "processing": "responding", "responding": "idle"}


class AssistModel(RemoteInput):
    FEATURES = (spec.SOUND_TAKEOVER,)
    INTERRUPTS = frozenset({"cancel"})

    def __init__(
        self,
        *,
        microphone: bool = True,
        home_assistant: bool = True,
        unsupported_modes: Sequence[str] = (),
        **kw: Any,
    ) -> None:
        self.microphone = microphone
        self.home_assistant = home_assistant
        self.unsupported_modes = frozenset(unsupported_modes)
        self.muted = False
        self.wake_word = {"enabled": True, "mode": "local", "phrases": ["hey bigscreen"]}
        self.session = "idle"
        self.last_outcome: str | None = None
        super().__init__(spec.ASSIST, **kw)

    def natural_state(self) -> str:
        return self.session

    def extra_state(self) -> dict[str, Any]:
        return {
            "wake_word": {**self.wake_word, "phrases": list(self.wake_word["phrases"])},
            "microphone": {"available": self.microphone, "muted": self.muted},
            "home_assistant": {"configured": self.home_assistant, "connected": self.home_assistant},
            "pipeline": "Fake pipeline" if self.home_assistant else None,
            "conversation": False,
            "partial_transcription": False,
            "last_outcome": self.last_outcome,
            "remote_input": self.remote_input(),
        }

    async def handle(self, command: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if command == "activate":
            if self.locked:
                raise Refusal("locked", "the session is locked")
            if not self.microphone or not self.home_assistant:
                raise Refusal("unavailable", "no microphone or no Home Assistant")
            if self.remote is not None:
                return {}  # nothing starts while a phone's turn runs
            starting = self.session == "idle"
            self.session = "listening"
            if starting:  # one hold from the start of the exchange to its end
                self.changed()
                await self.take_sound("assist_speech")
                if self.abandoned:  # it ended meanwhile
                    self.give_back()
                    await self.settle()
            return {}
        if command == "cancel":
            self._end("cancelled")
            await self.settle()
            return {}
        if command == "set_muted":
            self.muted = arguments["muted"]
            return {"muted": self.muted}
        # set_wake_word
        enabled = arguments["enabled"]
        mode = arguments.get("mode", self.wake_word["mode"])
        if enabled and mode == "off":
            raise Refusal("invalid_request", "enabled: true needs a mode other than off")
        if mode in self.unsupported_modes:
            raise Refusal("unsupported", f"this installation cannot provide {mode}")
        self.wake_word["enabled"] = enabled
        self.wake_word["mode"] = mode
        return dict(self.wake_word, phrases=list(self.wake_word["phrases"]))

    def _end(self, outcome: str) -> None:
        if self.session != "idle":
            # last_outcome is set before State returns to idle (section 4).
            self.last_outcome = outcome
            self.session = "idle"
            self.abandon()
            self.give_back()

    def step(self) -> str:
        """Move an active session to its next state; `responding` ends it as done."""
        following = WALK.get(self.session, "idle")
        if following == "responding" and self.taking:
            return self.session
        if following == "idle":
            self._end("done")
        else:
            if following == "responding":
                self.log("sound")
            self.session = following
        self.changed()
        return self.session

    def on_lock(self) -> None:
        self._end("cancelled")

    def reset(self) -> None:
        self.session = "idle"
        super().reset()
