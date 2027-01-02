"""Fake components with one deliberate fault each: every check must be able to fail.

`MUTANTS` maps a name to (model class, interface class or None, the check that must fail, a text
the failure must contain). `PASSING` are variants that are allowed by the contract and exercise
the less common paths of the checks.
"""

import asyncio
import json
import time

from dbus_next.constants import PropertyAccess
from dbus_next.service import dbus_property

from bigscreen_contract.fakes.ambient import AmbientModel
from bigscreen_contract.fakes.assist import AssistModel
from bigscreen_contract.fakes.glance import GlanceModel, Overlay
from bigscreen_contract.fakes.model import Refusal
from bigscreen_contract.fakes.service import TIMED_OUT, BridgePorts, ContractInterface

# --- request-level faults, for any model --------------------------------------------------------


def rewriting(base, rewrite):
    """A subclass of `base` whose execute() rewrites the request text first."""

    class Rewriting(base):
        async def execute(self, text):
            return await super().execute(rewrite(text))

    return Rewriting


def _coerce(text):
    try:
        request = json.loads(text)
    except ValueError:
        return text
    if (
        isinstance(request, dict)
        and isinstance(request.get("interval"), str)
        and request["interval"].isdigit()
    ):
        request["interval"] = int(request["interval"])
        return json.dumps(request)
    return text


def _drop_unknown(text):
    try:
        request = json.loads(text)
    except ValueError:
        return text
    if isinstance(request, dict) and "zz_unknown" in request:
        del request["zz_unknown"]
        return json.dumps(request)
    return text


CoercesTypes = rewriting(AmbientModel, _coerce)
AcceptsUnknownArgument = rewriting(AmbientModel, _drop_unknown)


class ForgetsIds(GlanceModel):
    def _remember(self, request_id, reply):
        pass


class ExecutesTwice(AmbientModel):
    async def execute(self, text):
        try:
            request = json.loads(text)
            remembered = request["id"] in self._replies
        except (ValueError, TypeError, KeyError):
            remembered = False
        if remembered:
            await super().execute(json.dumps({**request, "id": request["id"] + "-again"}))
        return await super().execute(text)


class EchoesBadId(AssistModel):
    async def execute(self, text):
        reply = json.loads(await super().execute(text))
        try:
            request_id = json.loads(text).get("id")
        except (ValueError, AttributeError):
            request_id = None
        if isinstance(request_id, str):
            reply["id"] = request_id
        return json.dumps(reply)


class UnknownCommandIsInvalid(AssistModel):
    async def _dispatch(self, request):
        if request.get("command") == "zz_unknown_command":
            raise Refusal("invalid_request", "unknown")
        return await super()._dispatch(request)


class NewErrorCode(AssistModel):
    async def execute(self, text):
        return (await super().execute(text)).replace('"unsupported"', '"no_such_thing"')


class AcceptsOversize(GlanceModel):
    MAX_REQUEST_BYTES = 10**9


class StateChangedOnEveryCall(AmbientModel):
    async def execute(self, text):
        reply = await super().execute(text)
        self.on_change()
        return reply


class SlowGetState(AssistModel):
    async def _dispatch(self, request):
        if request.get("command") == "get_state":
            await asyncio.sleep(1.1)
        return await super()._dispatch(request)


class ExtraCapability(AmbientModel):
    def capabilities(self):
        return [*super().capabilities(), "zz_extra"]


class StricterBounds(GlanceModel):
    async def handle(self, command, arguments):
        if arguments.get("priority") == 100:
            raise Refusal("invalid_request", "priority must be below 100")
        return await super().handle(command, arguments)


class MessageCappedAt200(GlanceModel):
    async def handle(self, command, arguments):
        if len(arguments.get("content", {}).get("message", "")) > 200:
            raise Refusal("invalid_request", "content.message is longer than 200 characters")
        return await super().handle(command, arguments)


def _short_message(text):
    request = json.loads(text)
    content = request.get("content") if isinstance(request, dict) else None
    if isinstance(content, dict) and "message" in content:
        content["message"] = "m"
        return json.dumps(request)
    return text


AcceptsAnyMessage = rewriting(GlanceModel, _short_message)


# --- interface-level faults ---------------------------------------------------------------------


class NoStateChangedInterface(ContractInterface):
    def StateChanged(self):  # replaces the signal: nothing is emitted
        return None


class NoPropertiesChangedInterface(ContractInterface):
    def emit_properties_changed(self, changed, invalidated=()):
        return None


class WritableVersionInterface(ContractInterface):
    @dbus_property(access=PropertyAccess.READ)
    def Protocol(self) -> "u":
        return 1

    @dbus_property(access=PropertyAccess.READ)
    def State(self) -> "s":
        return self.model.state

    @dbus_property()
    def Version(self) -> "s":
        return self.model.version

    @Version.setter
    def Version(self, value: "s"):
        self.model.version = value


class WrongProtocolInterface(ContractInterface):
    @dbus_property(access=PropertyAccess.READ)
    def Protocol(self) -> "u":
        return 2


class StatePropertyLagsInterface(ContractInterface):
    @dbus_property(access=PropertyAccess.READ)
    def State(self) -> "s":
        return self.model.spec.quiet_state


# --- Glance faults ------------------------------------------------------------------------------


class NinthOverlayAccepted(GlanceModel):
    MAX_QUEUED = 9


class KeyDoesNotReplace(GlanceModel):
    async def _arrive(self, overlay):
        overlay.key = None
        return await super()._arrive(overlay)


class LowPriorityPreempts(GlanceModel):
    async def _arrive(self, overlay):
        if self.active is not None and not overlay.direct:
            overlay.priority = max(overlay.priority, self.active.priority + 1)
        return await super()._arrive(overlay)


class NoBegin(GlanceModel):
    async def _arrive(self, overlay: Overlay):
        overlay.pause_media = False
        return await super()._arrive(overlay)


class TakesTwice(GlanceModel):
    async def _interrupt(self, overlay, presentation):
        await super()._interrupt(overlay, presentation)
        if overlay.interruption and self.interruptions is not None:
            await self.interruptions.guard("glance", "again")
            await self.interruptions.begin("glance", "again")


class TakesAgainAtDismiss(GlanceModel):
    """A second Begin once the first has long been counted."""

    async def settle(self):
        if self.pending_ends and self.interruptions is not None:
            await self.interruptions.begin("glance", "again")
        await super().settle()


class ShowsStateBeforeReply(GlanceModel):
    """Shows State while `Begin` still waits for its answer, which the contract allows."""

    async def _interrupt(self, overlay, presentation):
        self.asked_bridge = asyncio.create_task(super()._interrupt(overlay, presentation))
        await asyncio.sleep(0)  # `Begin` is on its way


class BeginsAfterShowing(GlanceModel):
    """Maps the fullscreen overlay first and calls `Begin` a while later: not allowed."""

    async def _interrupt(self, overlay, presentation):
        if presentation == "passive":
            return await super()._interrupt(overlay, presentation)
        ask = super()._interrupt

        async def later():
            await asyncio.sleep(0.5)
            await ask(overlay, presentation)

        self.asked_bridge = asyncio.create_task(later())


class EndsBeforeFocus(GlanceModel):
    """Sends End and gives the focus back a little later, without waiting for the answer."""

    async def _dismiss(self, overlay):
        if overlay.interruption and self.interruptions is not None:
            self.ending = asyncio.create_task(self.interruptions.end(overlay.interruption))
            await asyncio.sleep(0.1)
        await super()._dismiss(overlay)


class NeverReportsInterruption(GlanceModel):
    def extra_state(self):
        return {**super().extra_state(), "interruption": False}


class LateInterruption(GlanceModel):
    """Reports the interruption a while after State changed, as when Begin's reply comes later."""

    held_at = 0.0

    async def _interrupt(self, overlay, presentation):
        await super()._interrupt(overlay, presentation)
        self.held_at = time.monotonic()

    def extra_state(self):
        state = super().extra_state()
        if time.monotonic() - self.held_at < 0.3:
            state["interruption"] = False
        return state


class NoEnd(GlanceModel):
    async def settle(self):
        self.pending_ends.clear()


class EndsWrongId(GlanceModel):
    async def settle(self):
        self.pending_ends[:] = ["fake-other" for _ in self.pending_ends]
        await super().settle()


class EndsAtOnce(GlanceModel):
    async def _interrupt(self, overlay, presentation):
        await super()._interrupt(overlay, presentation)
        if overlay.interruption and self.interruptions is not None:
            await self.interruptions.end(overlay.interruption)


class OtherEndsAround(GlanceModel):
    """Ends an older interruption before its own and again later: allowed."""

    async def settle(self):
        if self.pending_ends and self.interruptions is not None:
            await self.interruptions.end("fake-older")
        await super().settle()

    async def _show(self, arguments):
        result = await super()._show(arguments)
        if self.interruptions is not None:
            await self.interruptions.end("fake-older")
        return result


class GuardForPassive(GlanceModel):
    async def _arrive(self, overlay):
        result = await super()._arrive(overlay)
        if overlay.presentation == "passive" and self.interruptions is not None:
            await self.interruptions.guard("glance", "passive")
        return result


class ShowsWhileLocked(GlanceModel):
    def on_lock(self):
        pass

    async def handle(self, command, arguments):
        locked, self.locked = self.locked, False
        try:
            return await super().handle(command, arguments)
        finally:
            self.locked = locked


class LeaksUrlInState(GlanceModel):
    async def _show(self, arguments):
        content = arguments["content"]
        if "url" in content and "title" not in content:
            arguments = {**arguments, "content": {**content, "title": content["url"]}}
        return await super()._show(arguments)


class UntrustedAccepted(GlanceModel):
    def _check_url(self, url):
        pass


class NoForward(GlanceModel):
    def _needs_resolving(self, experience, content):
        return False


class DashboardBuild(GlanceModel):
    def __init__(self, **kw):
        super().__init__(dashboard=True, **kw)


# --- Ambient faults -----------------------------------------------------------------------------


class NextWhenIdleSucceeds(AmbientModel):
    async def handle(self, command, arguments):
        if command == "next" and not self.active:
            return {}
        return await super().handle(command, arguments)


class ConfigureDropsKey(AmbientModel):
    async def handle(self, command, arguments):
        result = await super().handle(command, arguments)
        return {k: v for k, v in result.items() if k != "interval"} if command == "configure" else result


class AmbientStartsLocked(AmbientModel):
    async def handle(self, command, arguments):
        locked, self.locked = self.locked, False
        try:
            return await super().handle(command, arguments)
        finally:
            self.locked = locked


class RefusesUnknownAlbums(AmbientModel):
    async def handle(self, command, arguments):
        if command == "configure" and arguments.get("albums"):
            raise Refusal("not_found", "no such album")
        return await super().handle(command, arguments)


class StartRefusedForRemote(AmbientModel):
    """Refuses a start from the remote (a stand-in for "while the television is busy")."""

    async def handle(self, command, arguments):
        if command == "start" and arguments.get("reason") == "remote":
            raise Refusal("busy", "Glance is fullscreen")
        return await super().handle(command, arguments)


# --- Assist faults ------------------------------------------------------------------------------


# --- faults in the input from Couchloom Cast ------------------------------------------------------


class LacksMaxText(AssistModel):
    def remote_input(self):
        state = super().remote_input()
        del state["max_text"]
        return state


class HidesTheOrigin(AssistModel):
    origin = ""


class AnyCallerOpens(AssistModel):
    def check_open(self, request, trusted):
        super().check_open(request, True)


class CutsLongText(AssistModel):
    def check_open(self, request, trusted):
        text = request.get("text")
        super().check_open({**request, "text": text[:500]} if isinstance(text, str) else request, trusted)


class TwoTurnsAtOnce(AssistModel):
    def check_open(self, request, trusted):
        session, self.session = self.session, "idle"
        remote, self.remote = self.remote, None
        try:
            super().check_open(request, trusted)
        finally:
            self.session, self.remote = session, remote


class KeepsTheStreamOpen(AssistModel):
    def open_remote(self, request, send, close):
        return super().open_remote(request, send, lambda: None)


class BlamesThePhone(AssistModel):
    def finish_remote(self, last, outcome):
        super().finish_remote({**last, "reason": "caller"} if "reason" in last else last, outcome)


class BrokenStreamGoesOn(AssistModel):
    def remote_closed(self, broken=False):
        pass


class SilentTurnShows(AssistModel):
    def _show(self, state):
        self.session = state


class PhoneTakesTheSound(AssistModel):
    def open_remote(self, request, send, close):
        self.asking_bridge = asyncio.ensure_future(self.take_sound("assist_speech"))
        return super().open_remote(request, send, close)


class PhonesAnswerTakesTheSound(AssistModel):
    """As with `ducking` off, which is not the default."""

    def finish_remote(self, last, outcome):
        super().finish_remote(last, outcome)
        if last["type"] == "result":
            asyncio.get_running_loop().call_later(0.1, self._speak)

    def _speak(self):
        self.asking_bridge = asyncio.ensure_future(self.take_sound("assist_speech"))


class MuteNotReflected(AssistModel):
    def extra_state(self):
        state = super().extra_state()
        state["microphone"] = {"available": True, "muted": False}
        return state


class ListensWhileLocked(AssistModel):
    async def handle(self, command, arguments):
        locked, self.locked = self.locked, False
        try:
            return await super().handle(command, arguments)
        finally:
            self.locked = locked


class WrongOutcome(AssistModel):
    def _end(self, outcome):
        super()._end("done")


class NoMicrophone(AssistModel):
    def __init__(self, **kw):
        super().__init__(microphone=False, **kw)


class GoesOnByItself(AssistModel):
    """Moves from "listening" to "processing" just after a get_state."""

    async def _dispatch(self, request):
        result = await super()._dispatch(request)
        if request.get("command") == "get_state" and self.session == "listening":
            self.step()
        return result


class SlowCancel(AssistModel):
    async def handle(self, command, arguments):
        if command == "cancel":
            await asyncio.sleep(0)
        return await super().handle(command, arguments)


# --- taking the sound (section 5) ---------------------------------------------------------------


class ReleasedGlance(GlanceModel):
    """As released before the policy: no feature, and a fullscreen show only guards."""

    FEATURES = ()

    def __init__(self, **kw):
        super().__init__(default_pause_media=False, **kw)


class ReleasedAssist(AssistModel):
    FEATURES = ()

    async def take_sound(self, reason):
        pass


class ReleasedAmbient(AmbientModel):
    FEATURES = ()

    async def take_sound(self, reason):
        pass


class MapsBeforeReply(GlanceModel):
    async def _interrupt(self, overlay, presentation):
        if presentation != "passive":
            self.log("surface")
        await super()._interrupt(overlay, presentation)


class OptOutTakes(GlanceModel):
    async def _show(self, arguments):
        return await super()._show({**arguments, "pause_media": True})


class StoredDefaultOff(GlanceModel):
    """The setting `default_pause_media: false` is stored: allowed."""

    def __init__(self, **kw):
        super().__init__(default_pause_media=False, **kw)


class CardOptOutTakes(GlanceModel):
    async def _open(self, arguments):
        return await super()._open({**arguments, "pause_media": True})


class QuickMenuTakes(GlanceModel):
    NEVER_INTERRUPT = frozenset()


class TimerOnlyGuards(GlanceModel):
    NEVER_INTERRUPT = frozenset({"tv-controls", "timer"})


class WeatherOnlyGuards(GlanceModel):
    NEVER_INTERRUPT = frozenset({"tv-controls", "weather"})


class WithoutCards(GlanceModel):
    def experiences(self):
        return [e for e in super().experiences() if e["id"] not in ("timer", "weather")]


class SpeaksBeforeReply(AssistModel):
    async def take_sound(self, reason):
        self.log("sound")
        await super().take_sound(reason)


class AssistTakesNothing(AssistModel):
    async def take_sound(self, reason):
        pass


class AssistAnswersBeforeBegin(AssistModel):
    """Answers `activate` while `Begin` still waits for its answer."""

    async def take_sound(self, reason):
        self.asked_bridge = asyncio.create_task(super().take_sound(reason))
        await asyncio.sleep(0)  # `Begin` is on its way


class AssistWorksInOrder(AssistModel):
    """Allowed: answers `activate` and `cancel` at once, and asks for the sound and gives it back after
    that, one turn after the other, also for a turn that is over by then."""

    GIVING_BACK = 0.2  # seconds
    work = None

    async def take_sound(self, reason):
        self.turn_over = asyncio.Event()
        self.work = asyncio.create_task(self._turn(self.work, reason, self.turn_over))

    async def _turn(self, earlier, reason, over):
        if earlier is not None:
            await earlier
        options = {"release_audio": True, "resume": True}
        interruption = await self.interruptions.begin("assist", reason, options)
        await over.wait()
        await asyncio.sleep(self.GIVING_BACK)
        await self.interruptions.end(interruption)

    def _end(self, outcome):
        if self.session != "idle":
            self.turn_over.set()
        super()._end(outcome)


class AssistPlainBegin(AssistModel):
    async def take_sound(self, reason):
        self.hold = await self.interruptions.begin("assist", reason)


class AssistForgetsResume(AssistModel):
    async def take_sound(self, reason):
        self.hold = await self.interruptions.begin("assist", reason, {"release_audio": True})


class AmbientMapsBeforeReply(AmbientModel):
    async def take_sound(self, reason):
        self.log("surface")
        await super().take_sound(reason)


class AmbientNeverMaps(AmbientModel):
    def log(self, event):
        pass


class AmbientOwnReason(AmbientModel):
    async def take_sound(self, reason):
        await super().take_sound("slideshow")


class AmbientTakesTwice(AmbientModel):
    async def take_sound(self, reason):
        await super().take_sound(reason)
        first = self.hold
        await super().take_sound(reason)
        self.give_back()  # the second; the first is held as it should be
        self.hold = first


class AmbientNeverEnds(AmbientModel):
    async def settle(self):
        self.pending_ends.clear()


def saying(base, sound):
    """A `base` whose `get_state.sound` is `sound(shown, held, output)`: whether it is in a session, what
    it should say and what the bridge answered last."""

    class Says(base):
        def get_state(self):
            state = super().get_state()
            shown = state["state"] != self.spec.quiet_state
            output = self.interruptions.output if self.interruptions else "unknown"
            return {**state, "sound": sound(shown, state.get("sound"), output)}

    return Says


def silent_about_sound(base):
    class Omits(base):
        def get_state(self):
            return {key: value for key, value in super().get_state().items() if key != "sound"}

    return Omits


def _unknown_unless_held(shown, held, _output):
    return held or ("unknown" if shown else None)


GlanceSaysUnknown = saying(GlanceModel, _unknown_unless_held)
AssistSaysUnknown = saying(AssistModel, _unknown_unless_held)
AmbientSaysUnknown = saying(AmbientModel, _unknown_unless_held)


def saying_later(base, idle):
    """A `base` that says "unknown" without a take, but only a moment after it got its answer.
    `idle` tells from the state when it does not."""

    class SaysLater(base):
        since = None

        def get_state(self):
            state = super().get_state()
            if state["sound"] or idle(state):
                self.since = None
                return state
            self.since = self.since or time.monotonic()
            return {**state, "sound": "unknown" if time.monotonic() - self.since > 0.2 else None}

    return SaysLater


class KeepsGuardBesideLateTake(GlanceModel):
    """Ends the guard only together with a take that was adopted."""

    kept = None

    def _adopt_for(self, overlay, asked, interruption):
        self.kept, overlay.interruption = overlay.interruption, None
        return super()._adopt_for(overlay, asked, interruption)

    def _release(self, overlay):
        super()._release(overlay)
        if self.kept:
            self.pending_ends.append(self.kept)
            self.kept = None


class GlanceCountsTheGuard(GlanceModel):
    def get_state(self):
        state = super().get_state()
        return {**state, "sound": state["sound"] or ("unknown" if state["interruption"] else None)}


def ending_twice(base):
    """A subclass of `base` that sends every `End` two times."""

    class EndsTwice(base):
        async def settle(self):
            owed = list(self.pending_ends)
            await super().settle()
            for held in owed:
                self.interruptions.ended.discard(held)
                await self.interruptions.end(held)

    return EndsTwice


def ending_at_once(base):
    """A subclass of `base` that ends what it took as soon as it has it, and not again."""

    class EndsHold(base):
        async def take_sound(self, reason):
            await super().take_sound(reason)
            if not self.abandoned:
                self.give_back()
                await self.settle()

    return EndsHold


class ListsAtTheDeadline(BridgePorts):
    async def take(self, *args):
        interruption = await super().take(*args)
        await self.released()
        return interruption


class ListsAfterAnError(BridgePorts):
    async def _begin(self, *args):
        interruption, error = await super()._begin(*args)
        if error != TIMED_OUT:
            await self.released()
        return interruption, error


class NeverLists(BridgePorts):
    async def released(self):
        self.late.clear()


class EndsTheLateId(BridgePorts):
    async def take(self, owner, reason, wanted, _adopt):
        return await super().take(owner, reason, wanted)


class ForgetsWhatItEnded(BridgePorts):
    async def _end(self, interruption):
        self.ended.discard(interruption)
        await super()._end(interruption)


class AsksAgain(BridgePorts):
    async def _begin(self, *args):
        interruption, error = await super()._begin(*args)
        return await super()._begin(*args) if error == TIMED_OUT else (interruption, error)


def refusing(base):
    """A subclass of `base` that is `busy` while it waits for the bridge."""

    class Refuses(base):
        INTERRUPTS = frozenset()

    return Refuses


def queuing(base):
    """A subclass of `base` that carries a stop out only once the bridge has answered."""

    class Queues(base):
        def __init__(self, **kw):
            super().__init__(**kw)
            self.turn = asyncio.Lock()

        async def _dispatch(self, request):
            if request.get("command") == "get_state":
                return await super()._dispatch(request)
            async with self.turn:
                return await super()._dispatch(request)

    return Queues


def forgetting(base):
    """A subclass of `base` that carries on although it was stopped while it waited."""

    class Forgets(base):
        def abandon(self):
            pass

    return Forgets


class GlanceEndsAtOnce(GlanceModel):
    async def _interrupt(self, overlay, presentation):
        await super()._interrupt(overlay, presentation)
        if presentation == "fullscreen" and not self.abandoned:
            self._release(overlay)
            await self.settle()


class ExplicitTrueOnlyGuards(GlanceModel):
    async def _show(self, arguments):
        return await super()._show({**arguments, "pause_media": False})


class DropsGuardWhenTakeFailed(GlanceModel):
    async def _interrupt(self, overlay, presentation):
        guard = overlay.interruption
        await super()._interrupt(overlay, presentation)
        if guard and overlay.interruption == guard and presentation == "fullscreen":
            self._release(overlay)
            await self.settle()


class KeepsGuardBesideTake(GlanceModel):
    """Ends the guard only together with the take."""

    late = None

    async def _interrupt(self, overlay, presentation):
        guard, overlay.interruption = overlay.interruption, None
        self.late = guard
        await super()._interrupt(overlay, presentation)

    def _release(self, overlay):
        super()._release(overlay)
        if self.late:
            self.pending_ends.append(self.late)
            self.late = None


class EndsGuardBeforeTake(GlanceModel):
    async def _interrupt(self, overlay, presentation):
        if presentation == "fullscreen" and overlay.interruption:
            self._release(overlay)
            await self.settle()
        await super()._interrupt(overlay, presentation)


class EndsUnderPassive(GlanceModel):
    def _suspend(self, overlay):
        overlay.presentation = "passive"
        self._release(overlay)


class TakesAgainWhenBack(GlanceModel):
    async def _dismiss(self, overlay):
        await super()._dismiss(overlay)
        if self.active is not None and self.active.took:
            await self.interruptions.begin("glance", "glance_fullscreen")


class ComesBackPassive(GlanceModel):
    def _next(self):
        super()._next()
        if self.active is not None:
            self.active.presentation = "passive"


class SilentUnderPassive(GlanceModel):
    def sound(self):
        return super().sound() if self.state != "passive" else None


GlanceRefusesDismiss = refusing(GlanceModel)
AssistRefusesCancel = refusing(AssistModel)
AmbientRefusesStop = refusing(AmbientModel)
GlanceQueuesDismiss = queuing(GlanceModel)
AssistQueuesCancel = queuing(AssistModel)
AmbientQueuesStop = queuing(AmbientModel)
GlanceMapsAfterDismiss = forgetting(GlanceModel)
AssistLeaksCancelledTake = forgetting(AssistModel)
AmbientMapsAfterStop = forgetting(AmbientModel)
AssistEndsAtOnce = ending_at_once(AssistModel)
AmbientEndsAtOnce = ending_at_once(AmbientModel)
GlanceEndsTwice = ending_twice(GlanceModel)
AssistEndsTwice = ending_twice(AssistModel)
AmbientEndsTwice = ending_twice(AmbientModel)

FULLSCREEN = "glance.fullscreen_takes_the_sound"
OPT_OUT = "glance.explicit_opt_out_guards"
UNDER_PASSIVE = "glance.takeover_under_passive"
SPEECH = "assist.speech_takes_the_sound"
MANUAL = "ambient.manual_takes_the_sound"

MUTANTS = {
    "MapsBeforeReply": (MapsBeforeReply, None, FULLSCREEN, "before the bridge answered"),
    "ExplicitTrueOnlyGuards": (
        ExplicitTrueOnlyGuards,
        None,
        FULLSCREEN,
        "a fullscreen overlay with pause_media: true must call Begin",
    ),
    "GlanceEndsAtOnce": (GlanceEndsAtOnce, None, FULLSCREEN, "while it was still shown"),
    "EndsUnderPassive": (EndsUnderPassive, None, UNDER_PASSIVE, "below a passive one"),
    "TakesAgainWhenBack": (TakesAgainWhenBack, None, UNDER_PASSIVE, "exactly one Begin or Guard, got 2"),
    "ComesBackPassive": (ComesBackPassive, None, UNDER_PASSIVE, "fullscreen"),
    "SilentUnderPassive": (SilentUnderPassive, None, UNDER_PASSIVE, "while a passive overlay covers"),
    "OptOutEndsAtOnce": (GlanceEndsAtOnce, None, OPT_OUT, "while it was still shown"),
    "GlanceRefusesDismiss": (GlanceRefusesDismiss, None, FULLSCREEN, "dismiss while the bridge"),
    "GlanceQueuesDismiss": (GlanceQueuesDismiss, None, FULLSCREEN, "dismiss was not answered within 1 s"),
    "AssistQueuesCancel": (AssistQueuesCancel, None, SPEECH, "cancel was not answered within 1 s"),
    "AmbientQueuesStop": (AmbientQueuesStop, None, MANUAL, "stop was not answered within 1 s"),
    "GlanceMapsAfterDismiss": (GlanceMapsAfterDismiss, None, FULLSCREEN, "after the dismiss"),
    "DropsGuardWhenTakeFailed": (DropsGuardWhenTakeFailed, None, FULLSCREEN, "gave no hold"),
    "KeepsGuardBesideTake": (KeepsGuardBesideTake, None, FULLSCREEN, "the Guard must be ended"),
    "EndsGuardBeforeTake": (EndsGuardBeforeTake, None, FULLSCREEN, "before the take was answered"),
    "AssistEndsAtOnce": (AssistEndsAtOnce, None, SPEECH, "while it was still shown"),
    "AssistRefusesCancel": (AssistRefusesCancel, None, SPEECH, "cancel while the bridge"),
    "AssistLeaksCancelledTake": (AssistLeaksCancelledTake, None, SPEECH, "no End"),
    "AmbientEndsAtOnce": (AmbientEndsAtOnce, None, MANUAL, "while it was still shown"),
    "AmbientRefusesStop": (AmbientRefusesStop, None, MANUAL, "stop while the bridge"),
    "AmbientMapsAfterStop": (AmbientMapsAfterStop, None, MANUAL, "after the stop"),
    "GlanceEndsTwice": (GlanceEndsTwice, None, FULLSCREEN, "exactly one End"),
    "TimerOnlyGuards": (TimerOnlyGuards, None, FULLSCREEN, "a fullscreen timer must call Begin"),
    "WeatherOnlyGuards": (WeatherOnlyGuards, None, FULLSCREEN, "a fullscreen weather must call Begin"),
    "QuickMenuTakes": (QuickMenuTakes, None, OPT_OUT, "a fullscreen tv-controls must call Guard"),
    "CardOptOutTakes": (
        CardOptOutTakes,
        None,
        OPT_OUT,
        "a fullscreen timer with pause_media: false must call Guard",
    ),
    "OptOutTakes": (OptOutTakes, None, OPT_OUT, "must call Guard"),
    "OptOutMapsBeforeReply": (MapsBeforeReply, None, OPT_OUT, "before the bridge answered"),
    "OptOutEndsTwice": (GlanceEndsTwice, None, OPT_OUT, "exactly one End"),
    "SpeaksBeforeReply": (SpeaksBeforeReply, None, SPEECH, "before the bridge answered"),
    "AssistTakesNothing": (AssistTakesNothing, None, SPEECH, "no Begin or Guard"),
    "AssistPlainBegin": (AssistPlainBegin, None, SPEECH, "release_audio: true"),
    "AssistForgetsResume": (AssistForgetsResume, None, SPEECH, "resume: true"),
    "AssistEndsTwice": (AssistEndsTwice, None, SPEECH, "exactly one End"),
    "AmbientMapsBeforeReply": (AmbientMapsBeforeReply, None, MANUAL, "before the bridge answered"),
    "AmbientNeverMaps": (AmbientNeverMaps, None, MANUAL, "recorded no surface"),
    "AmbientOwnReason": (AmbientOwnReason, None, MANUAL, "ambient_manual"),
    "AmbientTakesTwice": (AmbientTakesTwice, None, MANUAL, "exactly one Begin or Guard"),
    "AmbientNeverEnds": (AmbientNeverEnds, None, MANUAL, "no End"),
    "AmbientEndsTwice": (AmbientEndsTwice, None, MANUAL, "exactly one End"),
    **{
        f"{key}{name}": (mutant, None, f"{key}.sound_in_state", text)
        for key, model in (("glance", GlanceModel), ("assist", AssistModel), ("ambient", AmbientModel))
        for name, mutant, text in (
            ("WithoutSound", silent_about_sound(model), "lacks 'sound'"),
            ("SaysFreeIdle", saying(model, lambda *_: "free"), "while idle"),
            ("SaysFree", saying(model, lambda _, held, __: held and "free"), "must be 'busy'"),
            (
                "SaysBusy",
                saying(model, lambda _, held, __: "busy" if held == "unknown" else held),
                "must be 'unknown'",
            ),
            ("SaysHeld", saying(model, _unknown_unless_held), "when the bridge gave no hold"),
            (
                "KeepsSound",
                saying(model, lambda _, held, output: held or (output if output != "unknown" else None)),
                "after the",
            ),
        )
    },
    **{
        f"{key}SaysUnknownLater": (
            saying_later(model, lambda state: state["state"] in ("idle", "interactive")),
            None,
            f"{key}.sound_in_state",
            "when the bridge gave no hold",
        )
        for key, model in (("glance", GlanceModel), ("assist", AssistModel), ("ambient", AmbientModel))
    },
    "GlanceCountsTheGuardLater": (
        saying_later(GlanceModel, lambda state: state["state"] != "interactive"),
        None,
        "glance.sound_in_state",
        "while only a Guard is held",
    ),
    "GlanceCountsTheGuard": (
        GlanceCountsTheGuard,
        None,
        "glance.sound_in_state",
        "while only a Guard is held",
    ),
    "CoercesTypes": (CoercesTypes, None, "c1.arguments.configure", 'interval="50"'),
    "ForgetsIds": (ForgetsIds, None, "c1.idempotent", "must return exactly the first reply"),
    "ExecutesTwice": (ExecutesTwice, None, "c1.idempotent", "ran the command again"),
    "EchoesBadId": (EchoesBadId, None, "c1.id-rules", 'must have the id ""'),
    "UnknownCommandIsInvalid": (UnknownCommandIsInvalid, None, "c1.command-rules", "expected unsupported"),
    "AcceptsUnknownArgument": (AcceptsUnknownArgument, None, "c1.unknown-argument", "zz_unknown"),
    "AcceptsOversize": (AcceptsOversize, None, "c1.oversize", "16385 bytes"),
    "StateChangedOnEveryCall": (StateChangedOnEveryCall, None, "c1.state-changed", "without a change"),
    "NoStateChanged": (AmbientModel, NoStateChangedInterface, "c1.state-changed", "no StateChanged"),
    "NoPropertiesChanged": (
        GlanceModel,
        NoPropertiesChangedInterface,
        "c1.state-property",
        "no PropertiesChanged",
    ),
    "WritableVersion": (
        AssistModel,
        WritableVersionInterface,
        "c1.properties",
        "setting Version must be refused",
    ),
    "WrongProtocol": (AmbientModel, WrongProtocolInterface, "c1.properties", "Protocol must be 1"),
    "StatePropertyLags": (GlanceModel, StatePropertyLagsInterface, "c1.state-property", "State differs"),
    "NewErrorCode": (NewErrorCode, None, "c1.command-rules", "closed list"),
    "SlowGetState": (SlowGetState, None, "c1.get-state", "must answer at once"),
    "StricterBounds": (StricterBounds, None, "c1.arguments.show", "valid by section 1"),
    "MessageCappedAt200": (MessageCappedAt200, None, "g2.content-rules", "201 characters"),
    "AcceptsAnyMessage": (AcceptsAnyMessage, None, "g2.content-rules", "an empty message"),
    "NinthOverlayAccepted": (NinthOverlayAccepted, None, "g2.queue", "a ninth queued overlay"),
    "KeyDoesNotReplace": (KeyDoesNotReplace, None, "g2.key-replace", "must not queue another"),
    "LowPriorityPreempts": (LowPriorityPreempts, None, "g2.queue", "the next shown must be q1"),
    "NoBegin": (NoBegin, None, "g5.interruption", "exactly one Begin"),
    "TakesTwice": (TakesTwice, None, "g5.interruption", "exactly one Begin"),
    "TakesAgainAtDismiss": (TakesAgainAtDismiss, None, "g5.interruption", "exactly one Begin"),
    "NoEnd": (NoEnd, None, "g5.interruption", "no End after the dismiss"),
    "EndsWrongId": (EndsWrongId, None, "g5.interruption", "End('fake-other',)"),
    "EndsAtOnce": (EndsAtOnce, None, "g5.interruption", "must be held while the overlay is shown"),
    "NeverReportsInterruption": (
        NeverReportsInterruption,
        None,
        "g5.interruption",
        "get_state.interruption must be true while held",
    ),
    "GuardForPassive": (GuardForPassive, None, "g5.interruption", "must not call Begin or Guard"),
    "ShowsWhileLocked": (ShowsWhileLocked, None, "g9.lock", "did not become idle"),
    "LeaksUrlInState": (LeaksUrlInState, None, "g2.trusted-url", "carries the signed URL"),
    "UntrustedAccepted": (UntrustedAccepted, None, "g2.url-rules", "expected untrusted"),
    "NoForward": (NoForward, None, "g6.forward", "the result must be"),
    "NextWhenIdleSucceeds": (NextWhenIdleSucceeds, None, "a3.start-stop", "next while idle"),
    "ConfigureDropsKey": (ConfigureDropsKey, None, "a3.configure", "must carry the new value"),
    "ConfigureDropsKeyResult": (ConfigureDropsKey, None, "c1.arguments.configure", "lacks interval"),
    "AmbientStartsLocked": (AmbientStartsLocked, None, "a9.lock", "start while locked"),
    "StartRefusedForRemote": (StartRefusedForRemote, None, "a9.start-overrides", "busy television"),
    "MuteNotReflected": (MuteNotReflected, None, "s4.mute", "must follow set_muted"),
    "ListensWhileLocked": (ListensWhileLocked, None, "s9.lock", "refused with locked"),
    "WrongOutcome": (WrongOutcome, None, "s4.activate-cancel", "must be cancelled"),
    "LacksMaxText": (LacksMaxText, None, "s4.input.state", "lacks 'max_text'"),
    "NoOrigin": (AssistModel, WritableVersionInterface, "s4.input.interface", "no property Origin"),
    "HidesTheOrigin": (HidesTheOrigin, None, "s4.input.turn", "must be the label"),
    "AnyCallerOpens": (AnyCallerOpens, None, "s4.input.caller", "expected untrusted"),
    "CutsLongText": (CutsLongText, None, "s4.input.rules", "expected invalid_request"),
    "TwoTurnsAtOnce": (TwoTurnsAtOnce, None, "s4.input.turn", "expected busy"),
    "KeepsTheStreamOpen": (KeepsTheStreamOpen, None, "s4.input.turn", "did not end and close"),
    "BlamesThePhone": (BlamesThePhone, None, "s4.input.television", "must end with cancelled, tv"),
    "BrokenStreamGoesOn": (BrokenStreamGoesOn, None, "s4.input.stream", "busy must be false"),
    "SilentTurnShows": (SilentTurnShows, None, "s4.input.silent", "changed get_state"),
    "PhoneTakesTheSound": (
        PhoneTakesTheSound,
        None,
        "assist.phone_takes_no_sound",
        "before its last object, got ['Begin']",
    ),
    "PhonesAnswerTakesTheSound": (
        PhonesAnswerTakesTheSound,
        None,
        "assist.phone_takes_no_sound",
        "with ducking on the answer",
    ),
    "BlamesThePhoneLocked": (BlamesThePhone, None, "s9.input-lock", "must end with cancelled, locked"),
}

# Released before section 5's policy: (model, the checks that must be skipped).
RELEASED = {
    "ReleasedGlance": (ReleasedGlance, (FULLSCREEN, OPT_OUT, UNDER_PASSIVE, "glance.sound_in_state")),
    "ReleasedAssist": (ReleasedAssist, (SPEECH, "assist.sound_in_state")),
    "ReleasedAmbient": (ReleasedAmbient, (MANUAL, "ambient.sound_in_state")),
}

# Allowed by the contract: (model, check id, a text the passing detail contains).
PASSING = {
    "ExtraCapability": (ExtraCapability, "c1.capabilities", "zz_extra"),
    "RefusesUnknownAlbums": (RefusesUnknownAlbums, "a3.configure", "albums: not_found"),
    "DashboardBuild": (DashboardBuild, "g2.open", "offers dashboard"),
    "StoredDefaultOff": (StoredDefaultOff, FULLSCREEN, "State seen during Begin"),
    "WithoutCardsTakes": (WithoutCards, FULLSCREEN, "offers no timer"),
    "WithoutCardsOptOut": (WithoutCards, OPT_OUT, "offers no weather"),
    "NoMicrophone": (NoMicrophone, "s4.activate-cancel", "activate: unavailable"),
    "NoMicrophoneLocked": (NoMicrophone, "s9.lock", ""),
    "NoMicrophoneState": (NoMicrophone, "c1.state-property", None),
    "NoMicrophoneTakeover": (NoMicrophone, SPEECH, None),
    "OtherEndsAround": (OtherEndsAround, "g5.interruption", "State seen during Begin"),
    "LateInterruption": (LateInterruption, "g5.interruption", "State seen during Begin"),
    "GoesOnByItself": (GoesOnByItself, "c1.state-property", ""),
    "SlowCancel": (SlowCancel, "s4.activate-cancel", "activate: ok"),
}
