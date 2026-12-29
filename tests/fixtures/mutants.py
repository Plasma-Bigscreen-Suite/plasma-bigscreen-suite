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
from bigscreen_contract.fakes.service import ContractInterface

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


MUTANTS = {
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
    "BlamesThePhoneLocked": (BlamesThePhone, None, "s9.input-lock", "must end with cancelled, locked"),
}

# Allowed by the contract: (model, check id, a text the passing detail contains).
PASSING = {
    "ExtraCapability": (ExtraCapability, "c1.capabilities", "zz_extra"),
    "RefusesUnknownAlbums": (RefusesUnknownAlbums, "a3.configure", "albums: not_found"),
    "DashboardBuild": (DashboardBuild, "g2.open", "offers dashboard"),
    "NoMicrophone": (NoMicrophone, "s4.activate-cancel", "activate: unavailable"),
    "NoMicrophoneLocked": (NoMicrophone, "s9.lock", ""),
    "NoMicrophoneState": (NoMicrophone, "c1.state-property", None),
    "OtherEndsAround": (OtherEndsAround, "g5.interruption", "State seen during Begin"),
    "LateInterruption": (LateInterruption, "g5.interruption", "State seen during Begin"),
    "GoesOnByItself": (GoesOnByItself, "c1.state-property", ""),
    "SlowCancel": (SlowCancel, "s4.activate-cancel", "activate: ok"),
}
