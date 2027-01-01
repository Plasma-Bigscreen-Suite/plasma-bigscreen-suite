"""The reference Glance (contracts.md sections 2, 5 and 9), without any window."""

from __future__ import annotations

import itertools
import uuid
from collections.abc import Awaitable, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from .. import spec
from .model import FROM_PERSON, ComponentModel, Refusal

# Content refused while the session is locked (section 9).
PRIVATE_TYPES = frozenset({"camera", "image", "video", "notification", "card"})
CARDS = frozenset({"timer", "weather"})  # never passive
PRIVATE_EXPERIENCES = CARDS | {"camera", "cameras", "image", "video", "dashboard", "tv-controls"}
EXPERIENCE_TYPES = {
    "camera": "camera",
    "cameras": "camera",
    "tv-controls": "experience",
    "image": "image",
    "video": "video",
    "dashboard": "experience",
    "timer": "timer",
    "weather": "weather",
}


class RequestPort(Protocol):
    """The bridge's `Requests.Glance` (section 6): the reply object, or None without a bridge."""

    def glance(self, request: dict[str, Any]) -> Awaitable[dict[str, Any] | None]: ...


@dataclass
class Overlay:
    overlay_id: str
    key: str | None
    content_type: str
    presentation: str
    title: str | None
    priority: int
    expandable: bool
    duration: float
    pause_media: bool
    experience: str | None = None
    direct: bool = False  # opened as an experience: minimize dismisses it
    person: bool = field(default_factory=FROM_PERSON.get)  # a person opened or expanded it
    remaining: float = 0.0
    started: float = 0.0
    timer: int | None = None
    expires_at: float = 0.0
    asked: object = None  # stands for its last call, until it gives the keyboard back
    called: str | None = None  # "take" or "guard" while focused, also when no bridge answered
    interruption: str | None = field(default=None, repr=False)
    took: bool = False  # `interruption` is a take, not a guard
    refs: tuple[str, ...] = ()  # what a person can select on a card
    suspended: bool = False  # it waits in the queue because a higher priority took its place
    expanded_from: str | None = None  # the presentation that minimize goes back to

    @property
    def focused(self) -> bool:
        return self.presentation != "passive"

    @property
    def holds_take(self) -> bool:
        return self.interruption is not None and self.took


class GlanceModel(ComponentModel):
    """What is on screen and the overlays suspended below it share one takeover: `interruption` of one
    of them. It goes on for as long as any of them needs it. To keep the fake small, nothing is asked of
    the bridge for an overlay that comes from the queue: a suspended one that needs only a guard comes
    back as a passive card, unless a takeover still covers it."""

    MAX_QUEUED = 8
    FEATURES = (spec.SOUND_TAKEOVER, spec.CARDS, spec.CARD_SELECT)
    INTERRUPTS = frozenset({"dismiss"})
    # The media interruption policy `never` (section 5): fullscreen is a Guard whatever was asked.
    NEVER_INTERRUPT = frozenset({"tv-controls"})

    def __init__(
        self,
        *,
        trusted_origins: Sequence[str] = (),
        requests: RequestPort | None = None,
        dashboard: bool = False,
        default_pause_media: bool = True,  # the stored setting; True without the key (section 5)
        **kw: Any,
    ) -> None:
        self.trusted_origins = tuple(o.rstrip("/") for o in trusted_origins)
        self.requests = requests
        self.dashboard = dashboard
        self.default_pause_media = default_pause_media
        self.active: Overlay | None = None
        self.queue: list[Overlay] = []
        self.forwarded: list[list[str]] = []  # the cameras of each request that waits for its answer
        self.opening = False  # an overlay is on its way to the screen or to another size
        self._ids = itertools.count(1)
        self._selecting = False
        super().__init__(spec.GLANCE, **kw)

    # --- state ---------------------------------------------------------------------------------

    def natural_state(self) -> str:
        return self.active.presentation if self.active else "idle"

    def experiences(self) -> list[dict[str, Any]]:
        ids = [e for e in spec.EXPERIENCE_PARAMS if e != "dashboard" or self.dashboard]
        return [
            {
                "id": e,
                "presentations": ["fullscreen"]
                if e == "tv-controls"
                else [p for p in spec.PRESENTATIONS if p != "passive" or e not in CARDS],
                "params": [a.name for a in spec.EXPERIENCE_PARAMS[e] if a.required],
            }
            for e in ids
        ]

    def extra_state(self) -> dict[str, Any]:
        active = self.active
        description = None
        if active is not None:
            expires = active.expires_at if active.duration else None
            description = {
                "overlay_id": active.overlay_id,
                "key": active.key,
                "content_type": active.content_type,
                "presentation": active.presentation,
                "title": active.title,
                "priority": active.priority,
                "expandable": active.expandable,
                "expires_at": expires,
            }
        return {
            "active": description,
            "queued": len(self.queue),
            "experience": active.experience if active and active.presentation == "fullscreen" else None,
            "experiences": self.experiences(),
            "interruption": any(overlay.interruption for overlay in self._stack()),
            "card_schema": spec.CARD_SCHEMA,
            "card_layouts": list(spec.CARD_LAYOUTS),
        }

    # --- commands ------------------------------------------------------------------------------

    async def handle(self, command: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if command == "show":
            return await self._show(arguments)
        if command == "open":
            return await self._open(arguments)
        if command == "expand":
            overlay = self._target(arguments)
            if not overlay.expandable:
                raise Refusal("invalid_request", "the overlay was shown with expandable: false")
            await self._expand(overlay)
            return {}
        if command == "minimize":
            await self._minimize(self._target(arguments))
            return {}
        if command == "dismiss":
            return await self._dismiss_command(arguments)
        # toggle
        if self.active is None:
            raise Refusal("not_found", "nothing is shown")
        if self.active.presentation == "passive":
            if not self.active.expandable:
                raise Refusal("invalid_request", "the overlay was shown with expandable: false")
            await self._expand(self.active)
        else:
            await self._minimize(self.active)
        return {}

    def _check_url(self, url: str) -> None:
        if spec.origin(url) not in self.trusted_origins:
            raise Refusal("untrusted", "the URL is not from a trusted origin")

    def _check_urls(self, value: object) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                if key == "url":
                    self._check_url(item)
                else:
                    self._check_urls(item)
        elif isinstance(value, list):
            for item in value:
                self._check_urls(item)

    def _check_experience(self, experience: str, params: dict[str, Any], presentation: str) -> None:
        if experience == "dashboard" and not self.dashboard:
            raise Refusal("unsupported", "this build has no web engine")
        fields = spec.EXPERIENCE_PARAMS.get(experience)
        if fields is None:
            raise Refusal("not_found", "no such experience")
        problem = spec.object_problem(fields, params, "params.")
        if problem:
            raise Refusal("invalid_request", problem)
        if experience in CARDS and presentation == "passive":
            raise Refusal("invalid_request", f"{experience} is interactive or fullscreen")

    def _needs_resolving(self, experience: str | None, content: dict[str, Any]) -> bool:
        if experience == "cameras":
            return any("sources" not in camera for camera in content["cameras"])
        return (experience == "camera" or content.get("type") == "camera") and "sources" not in content

    async def _request(self, command: str, arguments: dict[str, Any]) -> bool:
        """Ask Home Assistant through the bridge (section 6); whether that was delivered."""
        if self.requests is None:
            return False
        request_id = str(uuid.uuid4())  # never one of before a restart (section 6)
        reply = await self.requests.glance(
            {"request_id": request_id, "command": command, "arguments": arguments}
        )
        return bool(reply and reply.get("ok"))

    def _entities(self, content: dict[str, Any]) -> list[str]:
        cameras = content.get("cameras", [content])
        return [camera["entity"] for camera in cameras if "entity" in camera]

    def _answers_a_person(self, content: dict[str, Any]) -> bool:
        """Whether this is the camera of a request that was forwarded; that one is answered then."""
        entities = self._entities(content)
        if FROM_PERSON.get() or entities not in self.forwarded:
            return False
        self.forwarded.remove(entities)
        return True

    async def _forward(
        self, command: str, arguments: dict[str, Any], content: dict[str, Any]
    ) -> dict[str, Any]:
        if not await self._request(command, arguments):
            raise Refusal("unavailable", "no Home Assistant client is connected to the bridge")
        self.forwarded.append(self._entities(content))
        return {"overlay_id": None, "forwarded": True}

    async def _show(self, arguments: dict[str, Any]) -> dict[str, Any]:
        content = arguments["content"]
        kind = content["type"]
        duration = arguments.get("duration", 30)
        refs: tuple[str, ...] = ()
        if kind == "card":
            unsupported = spec.card_unsupported(content)
            if unsupported:
                raise Refusal("unsupported", f"content.{unsupported}")
            refs = spec.card_refs(content)
            if "expires" in content:  # duration 0 is "until dismissed"
                duration = min(duration or content["expires"], content["expires"])
        experience = content.get("experience") if kind == "experience" else None
        if experience is not None:
            presentation = arguments.get("presentation", "passive")
            self._check_experience(experience, content.get("params", {}), presentation)
        private = kind in PRIVATE_TYPES or experience in PRIVATE_EXPERIENCES
        if self.locked and private:
            raise Refusal("locked", "the session is locked")
        self._check_urls(content)
        if self._needs_resolving(experience, content.get("params", content)):
            return await self._forward("show", arguments, content.get("params", content))
        overlay = Overlay(
            overlay_id="",
            key=arguments.get("key"),
            content_type=EXPERIENCE_TYPES[experience] if experience else kind,
            presentation=arguments.get("presentation", "passive"),
            title=content.get("title"),
            priority=arguments.get("priority", 50),
            expandable=arguments.get("expandable", True),
            duration=duration,
            pause_media=arguments.get("pause_media", self.default_pause_media),
            experience=experience,
            refs=refs,
        )
        overlay.person = overlay.person or self._answers_a_person(content.get("params", content))
        return await self._arrive(overlay)

    async def _open(self, arguments: dict[str, Any]) -> dict[str, Any]:
        experience = arguments["experience"]
        params = arguments.get("params", {})
        self._check_experience(experience, params, arguments.get("presentation", "fullscreen"))
        if self.locked and experience in PRIVATE_EXPERIENCES:
            raise Refusal("locked", "the session is locked")
        self._check_urls(params)
        if self._needs_resolving(experience, params):
            return await self._forward("open", arguments, params)
        overlay = Overlay(
            overlay_id="",
            key=None,
            content_type=EXPERIENCE_TYPES[experience],
            presentation=arguments.get("presentation", "fullscreen"),
            title=params.get("title"),
            priority=100,
            expandable=True,
            duration=0,
            pause_media=arguments.get("pause_media", True),
            experience=experience,
            direct=True,
        )
        overlay.person = overlay.person or self._answers_a_person(params)
        return await self._arrive(overlay)

    async def _arrive(self, overlay: Overlay) -> dict[str, Any]:
        if overlay.key is not None:
            for existing in ([self.active] if self.active else []) + self.queue:
                if existing.key == overlay.key:
                    existing.title = overlay.title
                    existing.content_type = overlay.content_type
                    existing.priority = overlay.priority
                    existing.expandable = overlay.expandable
                    existing.refs = overlay.refs
                    if existing.expanded_from is None:
                        existing.person = overlay.person
                    self._restart(existing, overlay.duration)
                    return {"overlay_id": existing.overlay_id}
        active = self.active
        preempts = active is not None and self._preempts(overlay, active)
        if active is not None and not preempts:
            if len(self.queue) >= self.MAX_QUEUED:
                raise Refusal("busy", f"{self.MAX_QUEUED} overlays are already queued")
            overlay.overlay_id = f"o-{next(self._ids)}"
            overlay.remaining = overlay.duration
            self.queue.append(overlay)
            return {"overlay_id": overlay.overlay_id}
        if preempts and len(self.queue) >= self.MAX_QUEUED:
            raise Refusal("busy", f"{self.MAX_QUEUED} overlays are already queued")
        overlay.overlay_id = f"o-{next(self._ids)}"
        overlay.remaining = overlay.duration
        wanted = overlay.presentation
        overlay.presentation = "passive"
        self.opening = True
        if preempts:
            self._shelve(active)  # type: ignore[arg-type]
        try:
            await self._activate(overlay, wanted)
        finally:
            self.opening = False
        if preempts and self.active is overlay:
            self._suspend(active)  # type: ignore[arg-type]
        await self.settle()
        return {"overlay_id": overlay.overlay_id}

    def _preempts(self, overlay: Overlay, active: Overlay) -> bool:
        if overlay.priority <= active.priority:
            return False
        if not (active.person and active.focused):
            return True
        # What a person opened gives way only full screen to full screen, and comes back (section 2).
        return active.presentation == overlay.presentation == "fullscreen"

    def _target(self, arguments: dict[str, Any]) -> Overlay:
        wanted = arguments.get("overlay_id")
        if self.active is None or (wanted is not None and wanted != self.active.overlay_id):
            raise Refusal("not_found", "no such overlay is shown")
        return self.active

    async def _dismiss_command(self, arguments: dict[str, Any]) -> dict[str, Any]:
        if arguments.get("all") or arguments.get("overlay_id") is None:
            self.abandon()  # an overlay that waits for the bridge and is not `active` yet
        if arguments.get("all"):
            self._clear_queue()
            if self.active:
                await self._dismiss(self.active)
            return {}
        wanted = arguments.get("overlay_id")
        if wanted is None or (self.active and self.active.overlay_id == wanted):
            if self.active:
                await self._dismiss(self.active)
            return {}
        for queued in self.queue:
            if queued.overlay_id == wanted:
                await self._drop(queued)
                return {}
        raise Refusal("not_found", "no such overlay")

    # --- presentation, focus and media (section 5) --------------------------------------------

    def _left(self, overlay: Overlay) -> float:
        return max(0.0, overlay.remaining - (self.clock() - overlay.started))

    def _start_timer(self, overlay: Overlay) -> None:
        overlay.started = self.clock()
        overlay.expires_at = round(self.wall() + overlay.remaining, 3)
        if overlay.duration:
            overlay.timer = self.schedule(overlay.remaining, lambda: self._expire(overlay))

    def _restart(self, overlay: Overlay, duration: float) -> None:
        """What replaced the content of `overlay` brings its own time."""
        overlay.duration = overlay.remaining = duration
        if overlay is self.active:
            if overlay.timer is not None:
                self.cancel(overlay.timer)
                overlay.timer = None
            self._start_timer(overlay)

    def _expire(self, overlay: Overlay) -> None:
        if self.active is overlay:
            self._leave(overlay)
            self.active = None
            self._next()

    async def _activate(self, overlay: Overlay, presentation: str) -> None:
        await self._interrupt(overlay, presentation)
        if self.abandoned:
            self._next()
            return
        self._map(overlay, presentation)
        self.active = overlay
        self._start_timer(overlay)

    async def _interrupt(self, overlay: Overlay, presentation: str) -> None:
        """Take the sound, or Guard, and wait for the reply before taking the keyboard (section 5)."""
        self.abandoned = False
        if presentation == "passive" or self.interruptions is None:
            return
        takes = self._takes(overlay, presentation)
        holder = self._holder()
        if holder is not None and (holder is not overlay or takes or self._needed(but=overlay)):
            return  # the takeover that is held covers this one, and has to go on
        wanted = "take" if takes else "guard"
        if overlay.called == wanted:  # held, or asked for without getting it
            return
        overlay.called = wanted
        asked = overlay.asked = object()
        call = ("glance", f"glance_{presentation}")
        interruption = await self.asking(
            self.interruptions.take(
                *call, lambda: not self.abandoned, lambda late: self._adopt_for(overlay, asked, late)
            )
            if takes
            else self.interruptions.guard(*call)
        )
        if interruption is None:  # a guard held until now stays
            if self.abandoned:
                overlay.asked, self.over = None, True
                await self.settle()
            return
        if self.abandoned:
            self.pending_ends.append(interruption)
        elif self._holder() not in (None, overlay):  # a late take of one below covers this one meanwhile
            overlay.called = None
            self.pending_ends.append(interruption)
        else:
            # What it replaces ends only now that this was answered, with the focus still here.
            before, had_take = overlay.interruption, overlay.holds_take
            overlay.interruption, overlay.took = interruption, takes
            if before:
                self.pending_ends.append(before)
            if had_take:
                self._uncover()
        await self.settle()

    def _adopt_for(self, overlay: Overlay, asked: object, interruption: str) -> bool:
        """A reply after the deadline: hold it while the overlay that asked is shown or suspended."""
        if overlay.asked is not asked or self._holder() is not None:
            return False
        for other in self._stack():  # it covers all of them: their guards end
            if other.interruption:
                self.pending_ends.append(other.interruption)
                other.interruption = other.called = None
        overlay.called, overlay.interruption, overlay.took = "take", interruption, True
        return True

    def sound(self) -> str | None:
        return self.interruptions.output if self.interruptions and self._holder() else None

    def _takes(self, overlay: Overlay, presentation: str) -> bool:
        return (
            presentation == "fullscreen"
            and overlay.pause_media
            and overlay.experience not in self.NEVER_INTERRUPT
        )

    def _stack(self) -> list[Overlay]:
        """What is on screen, then what is suspended below it."""
        return ([self.active] if self.active else []) + [o for o in self.queue if o.suspended]

    def _holder(self) -> Overlay | None:
        """The overlay of the stack that has the takeover."""
        return next((o for o in self._stack() if o.holds_take), None)

    def _needed(self, but: Overlay) -> bool:
        """Whether an overlay of the stack other than `but` needs a takeover."""
        return any(o is not but and self._takes(o, o.presentation) for o in self._stack())

    def _uncover(self) -> None:
        """No takeover any more: a suspended overlay that needs a guard has none."""
        for overlay in self.queue:
            if overlay.suspended and not self._takes(overlay, overlay.presentation):
                overlay.presentation = "passive"

    def _hand_on(self, overlay: Overlay) -> None:
        """`overlay` needs nothing any more: its takeover goes to another that does, or is ended."""
        if overlay.holds_take:
            needing = (o for o in self._stack() if o is not overlay and self._takes(o, o.presentation))
            heir = next(needing, None)
            if heir is not None:
                self._pass(overlay, heir)
            else:
                self._uncover()
        self._release(overlay)

    def _pass(self, overlay: Overlay, heir: Overlay) -> None:
        heir.interruption, overlay.interruption = overlay.interruption, None
        heir.called, heir.took = "take", True

    async def _drop(self, overlay: Overlay) -> None:
        """Remove `overlay` from the queue; the bridge is asked before its takeover is ended."""
        active, holder = self.active, self._holder()
        needed = overlay.suspended and self._takes(overlay, overlay.presentation)
        self.queue.remove(overlay)
        downgrade = (
            needed
            and holder is not None
            and active is not None
            and active.focused
            and not self._needed(overlay)
        )
        if downgrade and holder is not active:  # which has it until its guard is answered
            self._pass(holder, active)  # type: ignore[arg-type]
        self._hand_on(overlay)
        if downgrade:
            await self._interrupt(active, active.presentation)  # type: ignore[arg-type,union-attr]
        await self.settle()

    def _clear_queue(self) -> None:
        for overlay in self.queue:
            self._release(overlay)
        self.queue.clear()

    def may_reconcile(self) -> bool:
        waits = any(o.called == "take" and not o.holds_take for o in self._stack())
        return not (self.opening or waits or (self.active is not None and self.active.focused))

    def _map(self, overlay: Overlay, presentation: str) -> None:
        if presentation != "passive" and overlay.presentation == "passive":
            self.log("surface")
        overlay.presentation = presentation

    async def _expand(self, overlay: Overlay) -> None:
        if overlay.presentation != "fullscreen":
            overlay.expanded_from = overlay.presentation
            overlay.person = overlay.person or FROM_PERSON.get()
            await self._present(overlay, "fullscreen")

    async def _minimize(self, overlay: Overlay) -> None:
        smaller, overlay.expanded_from = overlay.expanded_from, None
        if smaller is None and overlay.direct:
            await self._dismiss(overlay)
        else:
            await self._present(overlay, smaller or "passive")

    async def _present(self, overlay: Overlay, presentation: str) -> None:
        focused = overlay.focused
        if overlay.called == "take" and not overlay.holds_take and not self._takes(overlay, presentation):
            # What asked for the sound has ended, without an answer: a late one is not adopted.
            overlay.called = "guard" if overlay.interruption else None
            overlay.asked, self.over = None, True
        self.opening = True
        try:
            await self._interrupt(overlay, presentation)
            if not self.abandoned:
                # State changes before the focus surface would be mapped (section 9).
                self._map(overlay, presentation)
        finally:
            self.opening = False
        if presentation == "passive" and focused:
            self._hand_on(overlay)
        await self.settle()

    def _release(self, overlay: Overlay) -> None:
        overlay.called = overlay.asked = None
        self.over = True
        if overlay.interruption:
            self.pending_ends.append(overlay.interruption)
            overlay.interruption = None

    def _leave(self, overlay: Overlay) -> None:
        if overlay.timer is not None:
            self.cancel(overlay.timer)
            overlay.timer = None
        overlay.presentation = "passive"
        self.abandon()
        self._hand_on(overlay)

    def _shelve(self, overlay: Overlay) -> None:
        """Another takes its place; what it holds stays until that one is on screen."""
        overlay.remaining = self._left(overlay)
        if overlay.timer is not None:
            self.cancel(overlay.timer)
            overlay.timer = None
        self.active = None
        overlay.suspended = True
        self.queue.insert(0, overlay)

    def _suspend(self, overlay: Overlay) -> None:
        """The one that took its place is on screen. A take without an answer goes on waiting for it."""
        if not self._takes(overlay, overlay.presentation):
            self._hand_on(overlay)
            if self._holder() is None:
                overlay.presentation = "passive"
        elif overlay.interruption and not overlay.took:  # its guard: the keyboard is given back
            self.pending_ends.append(overlay.interruption)
            overlay.interruption = None

    def _next(self) -> None:
        if self.queue:
            overlay = self.queue.pop(0)
            overlay.suspended = False
            self.active = overlay
            self._start_timer(overlay)

    async def _dismiss(self, overlay: Overlay) -> None:
        self._leave(overlay)
        self.active = None
        self._next()
        await self.settle()

    async def select(self, ref: str) -> bool:
        overlay = self.active
        if overlay is None or overlay.presentation == "passive" or ref not in overlay.refs:
            raise ValueError("no card with this ref has the focus")
        if self._selecting:  # a press while the first is on its way
            return False
        self._selecting = True
        try:
            delivered = await self._request("select", {"overlay_id": overlay.overlay_id, "ref": ref})
        finally:
            self._selecting = False
        if delivered and self.active is overlay:
            await self._dismiss(overlay)
        self.changed()
        return delivered

    # --- lock and test hooks -------------------------------------------------------------------

    def on_lock(self) -> None:
        self.abandon()
        self._clear_queue()
        if self.active is not None:
            self._leave(self.active)
            self.active = None

    def reset(self) -> None:
        self.forwarded.clear()
        self._clear_queue()
        if self.active is not None:
            self._leave(self.active)
            self.active = None
        super().reset()
