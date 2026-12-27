"""The reference Ambient (contracts.md sections 3 and 9), without any window or photo."""

from __future__ import annotations

from typing import Any

from .. import spec
from .model import ComponentModel, Refusal

DEFAULTS: dict[str, Any] = {
    "enabled": True,
    "source": "scenic",
    "collection": "all",
    "style": "kenburns",
    "interval": 30,
    "show_clock": True,
    "show_date": True,
    "show_music": True,
    "idle_timeout": 600,
    "albums": [],
    "people": [],
    "people_match": "any",
    "favorites": False,
    "tags": [],
    "taken_after": None,
    "taken_before": None,
    "media": "both",
    "motion": "full",
    "cache_limit_mb": 2048,
    "paused_video_timeout": 600,
    "expose_photo_details": False,
    "overscan": 0,
}
COLLECTIONS = [{"id": "all", "name": "All scenes"}, {"id": "mountains", "name": "Mountains"}]
SCENES = [
    {"title": "Lake at dawn", "region": "Nowhere", "attribution": "Fake", "kind": "image"},
    {"title": "Ridge", "region": "Nowhere", "attribution": "Fake", "kind": "video"},
]
STATE_SETTINGS = (
    "enabled",
    "source",
    "collection",
    "style",
    "interval",
    "show_clock",
    "show_date",
    "show_music",
    "idle_timeout",
)


class AmbientModel(ComponentModel):
    FEATURES = (spec.SOUND_TAKEOVER,)
    INTERRUPTS = frozenset({"stop"})

    def __init__(self, **kw: Any) -> None:
        self.settings = dict(DEFAULTS)
        self.active = False
        self.scene = 0
        super().__init__(spec.AMBIENT, **kw)

    def natural_state(self) -> str:
        return "active" if self.active else "idle"

    def extra_state(self) -> dict[str, Any]:
        settings = self.settings
        return {
            **{key: settings[key] for key in STATE_SETTINGS},
            "collections": [dict(c) for c in COLLECTIONS],
            "immich": {
                "configured": False,
                "connected": False,
                "albums": list(settings["albums"]),
                "people": list(settings["people"]),
                "people_match": settings["people_match"],
                "favorites": settings["favorites"],
            },
            "current": dict(SCENES[self.scene]) if self.active else None,
            "sound": self._sound(),
        }

    def _sound(self) -> str | None:
        port = self.interruptions
        return port.output if port and (self.hold or (self.asker and port.late)) else None

    async def handle(self, command: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if command == "start":
            # An explicit start overrides every idle rule; only the lock refuses it (section 9).
            if self.locked:
                raise Refusal("locked", "the session is locked")
            if not self.active:
                await self.take_sound("ambient_manual")
                if self.abandoned:  # stopped or locked meanwhile
                    self.give_back()
                    await self.settle()
                    if self.locked:
                        raise Refusal("locked", "the session is locked")
                    return {}
                self.log("surface")
            self.active = True
        elif command == "stop":
            self.active = False
            self.abandon()
            self.give_back()
            await self.settle()
        elif command == "next":
            if not self.active:
                raise Refusal("not_ready", "Ambient is not running")
            self.scene = (self.scene + 1) % len(SCENES)
        else:  # configure
            collection = arguments.get("collection")
            if collection is not None and collection not in [c["id"] for c in COLLECTIONS]:
                raise Refusal("not_found", "there is no such collection")
            self.settings.update(arguments)
            return {key: self.settings[key] for key in arguments}
        return {}

    def on_lock(self) -> None:
        self.active = False
        self.abandon()
        self.give_back()

    def reset(self) -> None:
        self.active = False
        self.scene = 0
        super().reset()
