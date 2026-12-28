"""Glance: sections 2, 5 (the client side), 6 (requests to Home Assistant) and 9 (the lock)."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import Iterator
from typing import Any

from dbus_next import Message, MessageType
from dbus_next.errors import DBusError

from .. import spec
from ..client import Target
from ..registry import (
    EXPIRY_WINDOW,
    QUIET_WINDOW,
    SIGNAL_WINDOW,
    ContractViolation,
    Skipped,
    check,
    expect,
)
from . import takeover
from .common import expect_code, expect_ok, with_trusted
from .takeover import (
    ends_of,
    expect_abandoned,
    expect_after_reply,
    expect_guard,
    expect_held,
    expect_late_reply,
    expect_one_end,
    expect_sound,
    expect_sound_in_state,
    expect_take,
    prepare,
)

FOCUSED = ("interactive", "fullscreen")
EMOJI = "\U0001f600"  # one code point, two UTF-16 units, four bytes
LONGEST_HOST = "a." * 126 + "b"  # 253 characters


def note_content(title: str, **extra: Any) -> dict[str, Any]:
    return {"content": {"type": "notification", "title": title}, "duration": 0, **extra}


async def show(target: Target, title: str, **extra: Any) -> str:
    result = expect_ok(await target.call("show", **note_content(title, **extra)), f"show {title!r}")
    expect(isinstance(result.get("overlay_id"), str), "show must return an overlay_id string")
    return result["overlay_id"]


async def active(target: Target) -> dict[str, Any]:
    state = await target.state()
    expect(state["active"] is not None, "an overlay should be shown, but active is null")
    return state["active"]


@check("g2.show-notification", "2", components=["glance"])
async def show_notification(target: Target) -> None:
    """show of a notification: an overlay_id, State passive, active describes it."""
    overlay_id = await show(target, "Contract notification")
    await target.wait_state("passive")
    state = await target.state()
    described = state["active"]
    expect(
        described is not None and set(spec.ACTIVE_KEYS) <= set(described), "active must have the eight keys"
    )
    expect(described["overlay_id"] == overlay_id, "active.overlay_id is not the id show returned")
    expect(described["content_type"] == "notification", "active.content_type must be notification")
    expect(described["presentation"] == "passive", "a show without presentation is passive")
    expect(
        state["queued"] == 0 and state["experience"] is None, "nothing is queued and no experience is open"
    )


@check("g2.content-rules", "2", components=["glance"])
async def content_rules(target: Target) -> None:
    """Content rules of section 2: types, message length, item and camera counts."""
    cases = [
        ("an unknown content type", {"content": {"type": "zz_unknown", "title": "x"}}),
        ("an empty message", {"content": {"type": "notification", "title": "x", "message": ""}}),
        (
            "a message of 501 characters",
            {"content": {"type": "notification", "title": "x", "message": "m" * 501}},
        ),
        ("a sensor without items", {"content": {"type": "sensor", "title": "x", "items": []}}),
        (
            "a sensor with 9 items",
            {"content": {"type": "sensor", "title": "x", "items": [{"label": "a", "value": "1"}] * 9}},
        ),
        (
            "a camera with an empty sources list",
            {"content": {"type": "camera", "entity": "camera.door", "sources": []}},
        ),
        ("an entity that is not a camera", {"content": {"type": "camera", "entity": "light.door"}}),
    ]
    for label, arguments in cases:
        expect_code(await target.call("show", **arguments), "invalid_request", f"show with {label}")
    for count in (1, 7):
        cameras = [{"entity": f"camera.c{i}"} for i in range(count)]
        reply = await target.call("open", experience="cameras", params={"cameras": cameras})
        expect_code(reply, "invalid_request", f"open cameras with {count} cameras")
    for length in (201, 500):  # a message may be longer than a title
        content = {"type": "notification", "title": "x", "message": "m" * length}
        reply = await target.call("show", content=content)
        expect_ok(reply, f"show with a message of {length} characters")


@check("g2.url-rules", "2", components=["glance"])
async def url_rules(target: Target) -> None:
    """URLs: http or https, no user-info, a trusted origin, else refused."""
    reply = await target.call("show", content={"type": "image", "url": "https://untrusted.invalid/x.jpg"})
    expect_code(reply, "untrusted", "an image from an origin that is not trusted")
    seen = []
    for url in (
        "ftp://untrusted.invalid/x.jpg",
        "file:///etc/hostname",
        "https://user:secret@untrusted.invalid/x",
    ):
        reply = await target.call("show", content={"type": "image", "url": url})
        expect(
            not reply.ok and reply.code in ("invalid_request", "untrusted"),
            f"the URL {url} must be refused, got " + ("ok" if reply.ok else str(reply.code)),
        )
        seen.append(f"{url.split(':')[0]}: {reply.code}")
    target.note("; ".join(seen))


@check("g2.trusted-url", "2", components=["glance"], needs=["trusted_origin"])
async def trusted_url(target: Target) -> None:
    """A URL on a trusted origin is accepted, and get_state never shows it."""
    marker = "authSig=contractmarker7351"
    url = f"{target.trusted_origin}/api/camera_proxy/camera.door?{marker}"
    expect_ok(
        await target.call("show", content={"type": "image", "url": url}, duration=0),
        "an image URL on the trusted origin",
    )
    text = json.dumps(await target.state())
    expect(url not in text and "contractmarker7351" not in text, "get_state carries the signed URL")


@check("g2.key-replace", "2", components=["glance"])
async def key_replace(target: Target) -> None:
    """A show with the key of a shown overlay replaces it in place."""
    await show(target, "first", key="contract-door")
    await show(target, "queued", key="contract-other")
    before = await target.state()
    await show(target, "replaced", key="contract-door")
    after = await target.state()
    expect(after["queued"] == before["queued"] == 1, "replacing by key must not queue another overlay")
    expect(after["active"]["title"] == "replaced", "the active overlay must show the new title")


@check("g2.queue", "2", components=["glance"])
async def queue(target: Target) -> None:
    """Equal priority queues first in, first out, at most 8; a ninth is busy."""
    await show(target, "q0")
    for i in range(1, 9):
        await show(target, f"q{i}")
    expect((await target.state())["queued"] == 8, "eight overlays should be queued")
    expect_code(await target.call("show", **note_content("q9")), "busy", "a ninth queued overlay")
    for i in (1, 2):
        expect_ok(await target.call("dismiss"), "dismiss the active overlay")
        expect((await active(target))["title"] == f"q{i}", f"after a dismiss the next shown must be q{i}")


@check("g2.preempt", "2", components=["glance"])
async def preempt(target: Target) -> None:
    """A higher priority preempts; the preempted overlay returns afterwards."""
    low = await show(target, "low", priority=10)
    await show(target, "high", priority=90)
    expect((await active(target))["title"] == "high", "the higher priority must become active")
    expect((await target.state())["queued"] == 1, "the preempted overlay waits at the head of the queue")
    expect_ok(await target.call("dismiss"), "dismiss")
    expect((await active(target))["overlay_id"] == low, "the preempted overlay must come back")


@check("g2.duration", "2", components=["glance"])
async def duration(target: Target) -> None:
    """duration: 1 ends the overlay; expires_at is in UTC seconds."""
    shown_at = time.time()
    expect_ok(
        await target.call("show", content={"type": "notification", "title": "short"}, duration=1), "show"
    )
    expires = (await active(target))["expires_at"]
    expect(
        isinstance(expires, int | float) and abs(expires - (shown_at + 1)) < 2,
        f"expires_at must be about now + 1 in UTC seconds, got {expires!r}",
    )
    await target.wait_state("idle", timeout=EXPIRY_WINDOW)


@check("g2.expand-minimize", "2", components=["glance"])
async def expand_minimize(target: Target) -> None:
    """expand takes focus, minimize gives it back; unknown ids and expandable: false are refused."""
    await show(target, "expand me")
    expect_ok(await target.call("expand"), "expand")
    await target.wait_state(*FOCUSED)
    expect_ok(await target.call("minimize"), "minimize")
    await target.wait_state("passive")
    expect_code(
        await target.call("expand", overlay_id="zz-unknown"), "not_found", "expand of an unknown overlay"
    )
    expect_ok(await target.call("dismiss", all=True), "dismiss")
    await show(target, "fixed", expandable=False)
    expect_code(
        await target.call("expand"), "invalid_request", "expand of an overlay shown with expandable: false"
    )


@check("g2.open", "2", components=["glance"])
async def open_experience(target: Target) -> None:
    """open tv-controls is fullscreen; minimize closes it; unknown and absent experiences are refused."""
    expect_ok(await target.call("open", experience="tv-controls"), "open tv-controls")
    await target.wait_state("fullscreen")
    expect((await target.state())["experience"] == "tv-controls", "experience must be tv-controls")
    expect_ok(await target.call("minimize"), "minimize")
    await target.wait_state("idle")
    expect_code(
        await target.call("open", experience="zz-unknown"), "not_found", "open of an unknown experience"
    )
    if "dashboard" not in [e["id"] for e in (await target.state())["experiences"]]:
        params = (
            with_trusted(target, {"url": f"{spec.EXAMPLE_ORIGIN}/dashboard"})
            if target.trusted_origin
            else {"url": "https://untrusted.invalid/dashboard"}
        )
        reply = await target.call("open", experience="dashboard", params=params)
        expect_code(reply, "unsupported", "open dashboard in a build without it")
    else:
        target.note("this build offers dashboard")


@check("g2.toggle", "2", components=["glance"])
async def toggle(target: Target) -> None:
    """toggle: not_found when idle, passive to fullscreen and back."""
    expect_code(await target.call("toggle"), "not_found", "toggle with nothing shown")
    await show(target, "toggle me")
    expect_ok(await target.call("toggle"), "toggle")
    await target.wait_state("fullscreen")
    expect_ok(await target.call("toggle"), "toggle back")
    await target.wait_state("passive", "idle")


@check("g2.dismiss", "2", components=["glance"])
async def dismiss(target: Target) -> None:
    """dismiss of the active overlay, of a queued one by id, and of all."""
    await show(target, "d1")
    second = await show(target, "d2")
    await show(target, "d3")
    expect_ok(await target.call("dismiss", overlay_id=second), "dismiss of a queued overlay")
    expect((await target.state())["queued"] == 1, "the queued overlay must be gone")
    expect_ok(await target.call("dismiss"), "dismiss of the active overlay")
    expect((await active(target))["title"] == "d3", "the next overlay must be shown")
    await show(target, "d4")
    expect_ok(await target.call("dismiss", all=True), "dismiss all")
    await target.wait_state("idle")
    expect((await target.state())["queued"] == 0, "dismiss all must empty the queue")


def _calls(bridge: Any) -> str:
    return ", ".join(f"{c.member}{tuple(c.arguments)}" for c in bridge.calls) or "none"


async def _interruption_held(target: Target) -> bool:
    return (await target.state())["interruption"] is True


async def _ping_from_bridge(target: Target) -> None:
    """A barrier: what the component sent the bridge before this call is recorded when it returns.

    D-Bus keeps the order between one sender and one receiver, so this holds for a component that
    calls `Begin` on the connection that owns its bus name. Nothing that it sends later is waited for.
    """
    ping = Message(
        destination=target.bus_name,
        path=target.spec.path,
        interface="org.freedesktop.DBus.Peer",
        member="Ping",
    )
    failed = "the component did not answer org.freedesktop.DBus.Peer.Ping, so Begin cannot be counted"
    try:
        reply = await asyncio.wait_for(target.bridge.bus.call(ping), SIGNAL_WINDOW)  # type: ignore[union-attr]
    except TimeoutError:
        raise ContractViolation(f"{failed}: no reply within {SIGNAL_WINDOW:g} s") from None
    expect(reply.message_type == MessageType.METHOD_RETURN, f"{failed}: {reply.error_name}")


@check("g5.interruption", "5", components=["glance"], needs=["bridge"])
async def interruption(target: Target) -> None:
    """Fullscreen with pause_media calls Begin, End after focus is back; passive calls neither."""
    bridge = target.bridge

    async def observe(_call: Any) -> str:
        return await target.prop("State")

    bridge.on_begin = bridge.on_end = observe
    before = set(bridge.interruptions)
    request = note_content("media", presentation="fullscreen", pause_media=True)
    expect_ok(await target.call("show", **request), "show fullscreen with pause_media")
    await target.wait_state("fullscreen")

    def all_begins() -> list[Any]:
        return [c for c in bridge.calls if c.member == "Begin"]

    # The bridge is on another connection: its record of the call may follow the State just read.
    # Waiting for it would also accept a Begin that was sent only after the overlay was shown.
    await _ping_from_bridge(target)
    begins = all_begins()
    expect(len(begins) == 1, f"exactly one Begin before the fullscreen overlay, got {len(begins)}")
    expect(begins[0].arguments[0] == "glance", "the owner of Begin must be glance")
    # State and the Begin reply are not ordered by the contract: wait for interruption to follow.
    await target.wait_for(
        lambda: _interruption_held(target), SIGNAL_WINDOW, "get_state.interruption must be true while held"
    )
    target.note(f"State seen during Begin: {begins[0].observed}")
    began = [i.id for i in bridge.interruptions.values() if i.id not in before and i.kind == "begin"]
    expect(len(began) == 1, "Begin's interruption must be held while the overlay is shown")
    expect_ok(await target.call("dismiss"), "dismiss")
    # An End of an older interruption may come first; wait for the one Begin returned.
    # Waited for: End comes after focus is given back, which may be after the reply to dismiss.
    ends = await target.wait_for(
        lambda: [c for c in bridge.calls if c.member == "End" and c.arguments[0] == began[0]],
        SIGNAL_WINDOW,
        f"no End after the dismiss for {began[0]}, the id Begin returned (calls: {_calls(bridge)})",
    )
    # Answered, so that what State was during the call has been read.
    await target.wait_for(lambda: ends[0].replied, SIGNAL_WINDOW, "State could not be read during End")
    expect(
        ends[0].observed not in FOCUSED,
        f"End must come after focus is given back (State was {ends[0].observed})",
    )
    # What was sent before that End has been recorded by now. A Begin sent after it may still be on
    # its way; the passive part below then reports it.
    expect(len(all_begins()) == 1, f"exactly one Begin for the overlay, got {len(all_begins())}")
    bridge.calls.clear()
    await show(target, "passive")
    await target.wait_state("passive")
    started = time.monotonic()
    while time.monotonic() - started < QUIET_WINDOW / 3:
        await target.state()
    interrupting = [c for c in bridge.calls if c.member in ("Begin", "Guard")]
    expect(not interrupting, f"a passive overlay must not call Begin or Guard (calls: {_calls(bridge)})")


async def _fullscreen(target: Target, takes: bool, what: str, command: str, **arguments: Any) -> None:
    """Show `what` fullscreen: the right call, its reply awaited, and one End after a dismiss."""
    since = await prepare(target)
    expect_ok(await target.call(command, **arguments), f"{command} of {what}")
    if takes:
        call = await expect_take(target, what, "glance", "glance_fullscreen")
    else:
        call = await expect_guard(target, what, "glance")
    await target.wait_state("fullscreen")
    await expect_held(target, call, what)
    expect_ok(await target.call("dismiss"), "dismiss")
    await expect_one_end(target, call)
    await expect_after_reply(target, call, "surface", since)


async def _guarded(target: Target) -> Any:
    """An interactive overlay that takes the sound once it is expanded; its Guard."""
    await prepare(target)
    request = note_content("expand", presentation="interactive", pause_media=True)
    expect_ok(await target.call("show", **request), "show interactive")
    guard = await expect_guard(target, "an interactive overlay", "glance")
    await target.wait_state("interactive")
    target.bridge.calls.clear()
    return guard


async def _interactive_to_fullscreen(target: Target) -> None:
    """The take comes first and the Guard ends after its reply; without a hold the Guard stays."""
    guard = await _guarded(target)
    expect_ok(await target.call("expand"), "expand")
    take = await expect_take(target, "an expanded overlay", "glance", "glance_fullscreen")
    ends = await target.wait_for(
        lambda: ends_of(target, guard),
        SIGNAL_WINDOW,
        "the Guard must be ended once the expanded overlay has the sound",
    )
    expect(ends[0].time >= take.replied, "the Guard was ended before the take was answered")
    await target.wait_state("fullscreen")
    await expect_held(target, take, "an expanded overlay")
    expect_ok(await target.call("dismiss"), "dismiss")
    await expect_one_end(target, take)
    expect(len(ends_of(target, guard)) == 1, "the Guard must be ended exactly once")

    guard = await _guarded(target)

    async def refuse(_call: Any) -> None:
        raise DBusError("org.freedesktop.DBus.Error.Failed", "the kit refuses this Begin")

    target.bridge.on_begin = refuse
    expect_ok(await target.call("expand"), "expand")
    await target.wait_for(lambda: target.bridge.calls, SIGNAL_WINDOW, "no Begin for the expanded overlay")
    await target.wait_state("fullscreen")
    await expect_held(target, guard, "an overlay whose take gave no hold and that still has its Guard")
    expect_ok(await target.call("dismiss"), "dismiss")
    await expect_one_end(target, guard)


async def _cards(target: Target) -> list[tuple[str, dict[str, Any]]]:
    """The silent cards this Glance offers, with params for `open`."""
    weather = {"condition": "sunny", "temperature": 21, "unit": "°C"}
    cards = [
        ("timer", {"ends_at": int(time.time()) + 600, "duration": 600}),
        ("weather", {"current": weather}),
    ]
    offered = [e["id"] for e in (await target.state())["experiences"]]
    for name, _ in cards:
        if name not in offered:
            target.note(f"this build offers no {name}")
    return [card for card in cards if card[0] in offered]


@check("glance.fullscreen_takes_the_sound", "5", components=["glance"], needs=["bridge"])
async def fullscreen_takes_the_sound(target: Target) -> None:
    """Fullscreen, also a timer or weather card: Begin asks for the sound, its reply is awaited, one End."""
    # A `show` says pause_media: true, because a stored setting may stand in for an absent one.
    request = note_content("sound", presentation="fullscreen", pause_media=True)
    await _fullscreen(target, True, "a fullscreen overlay with pause_media: true", "show", **request)
    for name, params in await _cards(target):
        await _fullscreen(target, True, f"a fullscreen {name}", "open", experience=name, params=params)
    await _interactive_to_fullscreen(target)
    await expect_abandoned(target, ("show", request), ("dismiss", {}), "surface")


@check("glance.explicit_opt_out_guards", "5", components=["glance"], needs=["bridge"])
async def explicit_opt_out_guards(target: Target) -> None:
    """Fullscreen with pause_media: false, and tv-controls always: Guard, its reply awaited, one End."""
    request = note_content("opt out", presentation="fullscreen", pause_media=False)
    await _fullscreen(target, False, "a fullscreen overlay with pause_media: false", "show", **request)
    await _fullscreen(target, False, "a fullscreen tv-controls", "open", experience="tv-controls")
    for name, params in await _cards(target):
        opened = {"experience": name, "params": params, "pause_media": False}
        await _fullscreen(target, False, f"a fullscreen {name} with pause_media: false", "open", **opened)


@check("glance.takeover_under_passive", "5", components=["glance"], needs=["bridge"])
async def takeover_under_passive(target: Target) -> None:
    """A passive overlay comes and goes over a fullscreen one: no End, no second Begin, one End at last."""
    await prepare(target)
    below = note_content("below", presentation="fullscreen", pause_media=True, priority=10)
    # Both as the bridge: a passive overlay does not preempt what a person opened fullscreen (section 2).
    expect_ok(await target.call_as_bridge("show", **below), "show fullscreen")
    take = await expect_take(target, "a fullscreen overlay", "glance", "glance_fullscreen")
    await target.wait_state("fullscreen")
    above = note_content("above", presentation="passive", priority=90)
    expect_ok(await target.call_as_bridge("show", **above), "show passive with a higher priority")
    await target.wait_state("passive")
    await expect_held(target, take, "a fullscreen overlay below a passive one")
    await expect_sound(target, "free", "while a passive overlay covers the one that took the sound")
    expect_ok(await target.call("dismiss"), "dismiss")
    await target.wait_state("fullscreen")
    await expect_held(target, take, "a fullscreen overlay that came back")
    expect_ok(await target.call("dismiss"), "dismiss")
    await expect_one_end(target, take)


async def _late_take_beside_a_guard(target: Target) -> None:
    """An expanded overlay keeps its Guard while the take has no answer; a late one replaces it."""
    guard = await _guarded(target)
    answer = asyncio.Event()

    async def hold(_call: Any) -> None:
        await answer.wait()

    target.bridge.on_reply = hold
    try:
        expect_ok(await target.call("expand"), "expand")
        await target.wait_for(lambda: target.bridge.calls, SIGNAL_WINDOW, "no Begin for the expanded overlay")
        take = target.bridge.calls[0]
        expect(take.member == "Begin", f"an expanded overlay must call Begin, not {take.member}")
        await asyncio.sleep(
            max(0.0, take.time + takeover.TAKE_DEADLINE + takeover.PAST_DEADLINE - time.monotonic())
        )
        expect(not ends_of(target, guard), "the Guard was ended before the take was answered")
        answer.set()
        message = "the Guard was not ended once the late take was adopted"
        await target.wait_for(lambda: ends_of(target, guard), SIGNAL_WINDOW, message)
        await expect_held(target, take, "an expanded overlay")
        expect_ok(await target.call("dismiss"), "dismiss")
        await expect_one_end(target, take)
        expect(len(ends_of(target, guard)) == 1, "the Guard must be ended exactly once")
    finally:
        answer.set()
        target.bridge.on_reply = None


@check("glance.begin_timed_out", "5", components=["glance"], needs=["bridge"])
async def begin_timed_out(target: Target) -> None:
    """Begin without a clear answer: a late id is held while the asker is active, else List; one End."""
    await expect_late_reply(
        target, ("show", note_content("late", presentation="fullscreen", pause_media=True)), ("dismiss", {})
    )
    await _late_take_beside_a_guard(target)


@check("glance.sound_in_state", "2", components=["glance"], needs=["bridge"])
async def sound_in_state(target: Target) -> None:
    """get_state.sound says free, busy or unknown while the sound is held, and null otherwise."""
    shown = ("show", note_content("sound", presentation="fullscreen", pause_media=True))
    await expect_sound_in_state(target, shown, ("dismiss", {}))
    target.bridge.calls.clear()
    expect_ok(await target.call("show", **note_content("guard", presentation="interactive")), "show")
    await expect_guard(target, "an interactive overlay", "glance")
    await expect_sound(target, None, "while only a Guard is held", stays=True)


async def _need_cards(target: Target) -> dict[str, Any]:
    state = await target.state()
    if spec.CARDS not in (state.get("features") or []):
        raise Skipped(f"get_state.features does not list {spec.CARDS}: an older release")
    return state


def _card(layout: str, /, **extra: Any) -> dict[str, Any]:
    return {**spec.CARD_EXAMPLES[layout], **extra}


def _pictured(url: str) -> dict[str, Any]:
    return _card("poster_grid", items=[{"label": "Dune", "image": url}])


def _unsupported_cards() -> Iterator[tuple[str, dict[str, Any]]]:
    """Cards of another schema or layout; what else is wrong with them does not count."""
    large = spec.card_of_size(spec.MAX_CARD_BYTES + 1)
    for what, change in (("schema 2", {"schema": 2}), ("an unknown layout", {"layout": "zz_unknown"})):
        yield what, {**_card("text"), **change}
        yield f"{what} on a card too large", {**large, **change}
        yield f"{what} on a card with an unknown key", {**_card("text", zz_unknown=1), **change}
    yield "schema 2.0", _card("text", schema=2.0)
    yield "schema 2 with a malformed layout", {**_card("text", schema=2), "layout": "Not a name"}


def _brief(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)[:80]


def _card_probes() -> Iterator[tuple[str, dict[str, Any]]]:
    """Malformed cards, with one broken rule each."""
    for layout in spec.CARD_LAYOUTS:
        yield f"a {layout} card with the key zz_unknown", _card(layout, zz_unknown=1)
        for arg in spec.card_fields(layout):
            if arg.name == "type" or (arg in spec.CARD_COMMON and layout != "text"):
                continue
            for bad in spec.invalid_values(arg):
                content = _card(layout, **{arg.name: bad})
                if not spec.card_unsupported(content):  # another schema is not malformed
                    yield f"a {layout} card with {arg.name}={_brief(bad)}", content
            if arg.required:
                without = {k: v for k, v in _card(layout).items() if k != arg.name}
                yield f"a {layout} card without {arg.name}", without
        for name, value in (("unit", "kWh"), ("columns", ["Upstairs", "Downstairs"])):
            if name not in [arg.name for arg in spec.card_fields(layout)]:
                yield f"a {layout} card with {name}", _card(layout, **{name: value})
    for url in (
        "ftp://untrusted.invalid/x.jpg",
        "https://user:secret@untrusted.invalid/x.jpg",
        "https://@untrusted.invalid/x.jpg",
        "https://untrusted.invalid:0/x.jpg",
        "https://untrusted.invalid:99999/x.jpg",
        "https:///x.jpg",
        "https://192.168.1.999/x.jpg",
        "https://1.2.3.4./x.jpg",
        "https://-untrusted.invalid/x.jpg",
        "https://[1:2]/x.jpg",
        "https://[fe80::1%25eth0]/x.jpg",
    ):
        yield f"a card with the image {url}", _pictured(url)
    yield "an image whose host is a name of 254 characters", _pictured(f"https://{LONGEST_HOST}c/x.jpg")
    yield (
        "an image whose host has 253 characters and a final dot",
        _pictured(f"https://{LONGEST_HOST}./x.jpg"),
    )
    yield "an image whose host has a label of 64 characters", _pictured(f"https://{'a' * 64}.invalid/x.jpg")
    yield "an image with a port of 5000 digits", _pictured(f"https://untrusted.invalid:{'9' * 5000}/x.jpg")
    long = "a" * 65
    yield f"a card with layout={_brief(long)}", {**_card("text"), "layout": long}
    yield "a card with schema=1.5", _card("text", schema=1.5)
    yield "a malformed schema with an unknown layout", {**_card("text", schema="1"), "layout": "zz_unknown"}
    yield "a label of 121 emoji", _card("list", items=[{"label": EMOJI * 121}])
    for value in (1.1e308, -1.1e308):
        yield f"a chart card with the value {value}", _card("chart", items=[{"label": "x", "value": value}])
    yield "a ready card without items", _card("text", items=[])
    yield "an empty card without a summary", _card("text", state="empty", items=[])
    yield "an offline card with items", _card("text", state="offline", summary="Offline")
    short = {"label": "Target", "values": ["1", "2"]}
    yield "a row with fewer values than columns", _card("comparison", columns=["a", "b", "c"], items=[short])


async def _show_card(target: Target, what: str, content: dict[str, Any], **extra: Any) -> dict[str, Any]:
    """Show a card that must be accepted, and end it; what `active` said. Its refs are told nowhere."""
    reply = await target.call("show", content=content, **{"duration": 0, **extra})
    expect_ok(reply, f"show of {what}")
    described = await active(target)
    state = json.dumps(await target.state())
    expect_ok(await target.call("dismiss", all=True), "dismiss all")
    for ref in set(spec.card_refs(content)):
        expect(ref not in state, f"get_state carries a ref of {what}")
        told = any(ref in event for event in target.signals.overlay_events)
        expect(not told, f"OverlayEvent carries a ref of {what}")
    return described


async def _expect_malformed(target: Target, what: str, content: str) -> None:
    """`content` is JSON text a parser may refuse as a whole, and then the reply has no id."""
    request = f'{{"id": "{uuid.uuid4()}", "command": "show", "content": {content}}}'
    expect_code(await target.send_text(request), "invalid_request", f"show of {what}")


@check("glance.card_strict", "2", components=["glance"])
async def card_strict(target: Target) -> None:
    """A malformed card is invalid_request; another schema or an unknown layout is unsupported."""
    await _need_cards(target)
    for what, content in _card_probes():
        expect_code(await target.call("show", content=content), "invalid_request", f"show of {what}")
    for what, content in _unsupported_cards():
        expect_code(await target.call("show", content=content), "unsupported", what)
    huge = json.dumps(_card("chart", items=[{"label": "x", "value": 10**400}]))
    await _expect_malformed(target, "a chart card with an integer no double can hold", huge)
    surrogate = json.dumps(_card("text", title="a\ud800b"))
    await _expect_malformed(target, "a card with a lone surrogate", surrogate)
    strange = json.dumps(_card("text", **{"a\ud800b": 1}))
    await _expect_malformed(target, "a card with a lone surrogate in a key", strange)
    for arg in spec.CARD_COMMON:
        for value in spec.boundary_values(arg):
            what = f"a card with {arg.name} at its bound ({_brief(value)})"
            await _show_card(target, what, _card("text", **{arg.name: value}))
    integral = _card("text", schema=1.0, page_size=6.0, expires=60.0)
    await _show_card(target, "a card with the integers 1.0, 6.0 and 60.0", integral)
    for what, host in (
        ("an empty port", "untrusted.invalid:"),
        ("a port with leading zeros", "untrusted.invalid:00080"),
        ("an IPv4 host", "192.0.2.1"),
        ("an IPv6 host", "[2001:db8::1]"),
        ("a final dot", "untrusted.invalid."),
        ("a host of 253 characters", LONGEST_HOST),
    ):
        await _show_card(target, f"an image with {what}", _pictured(f"https://{host}/x.jpg"))
    await _show_card(target, "a label of 120 emoji", _card("list", items=[{"label": EMOJI * 120}]))
    for state in ("empty", "offline", "error"):
        content = _card("text", state=state, items=[], summary="Nothing here")
        await _show_card(target, f"a card in the state {state}", content)


@check("glance.card_size", "2", components=["glance"])
async def card_size(target: Target) -> None:
    """A card of 12000 bytes is shown, one byte more is invalid_request; a number counts by its value."""
    await _need_cards(target)
    limit = spec.MAX_CARD_BYTES
    await _show_card(target, f"a card of {limit} bytes", spec.card_of_size(limit))
    reply = await target.call("show", content=spec.card_of_size(limit + 1))
    expect_code(reply, "invalid_request", f"show of a card of {limit + 1} bytes")
    # Python writes these with the fraction, so the message is longer than what counts.
    spelled = {"schema": 1.0, "page_size": 6.0, "expires": 60.0}
    what = "bytes with numbers such as 1.0"
    await _show_card(target, f"a card of {limit} {what}", spec.card_of_size(limit, **spelled))
    reply = await target.call("show", content=spec.card_of_size(limit + 1, **spelled))
    expect_code(reply, "invalid_request", f"show of a card of {limit + 1} {what}")
    # And 1e3 is shorter than the 1000 that counts.
    large = json.dumps(spec.card_of_size(limit + 1, expires=1000), ensure_ascii=False, separators=(",", ":"))
    large = large.replace('"expires":1000', '"expires":1e3')
    await _expect_malformed(target, f"a card of {limit + 1} bytes with the number 1e3", large)
    chart = json.dumps(_card("chart", items=[{"label": "x", "value": 7351}])).replace(
        "7351", "1" + "0" * 5000
    )
    await _expect_malformed(target, "a chart card with a number of 5001 digits", chart)
    nested = json.dumps(_card("text", title="nested")).replace('"nested"', "[" * 3000 + "]" * 3000)
    await _expect_malformed(target, "a card with 3000 lists inside each other", nested)


@check("glance.card_layouts", "2", components=["glance"])
async def card_layouts(target: Target) -> None:
    """get_state names schema 1, the seven layouts and card_select; a small and a full card of each show."""
    state = await _need_cards(target)
    expect(state.get("card_schema") == spec.CARD_SCHEMA, f"card_schema must be {spec.CARD_SCHEMA}")
    expect(spec.CARD_SELECT in state["features"], f"features must list {spec.CARD_SELECT} beside cards")
    layouts = state.get("card_layouts")
    expect(
        isinstance(layouts, list) and sorted(map(str, layouts)) == sorted(spec.CARD_LAYOUTS),
        f"card_layouts must be the seven layouts, got {layouts!r}",
    )
    for layout in spec.CARD_LAYOUTS:
        cards = {f"a {layout} card": _card(layout), f"a full {layout} card": spec.full_card(layout)}
        for what, content in cards.items():
            described = await _show_card(target, what, content)
            expect(described["content_type"] == "card", "active.content_type must be card")


@check("glance.card_locked", "2", components=["glance"], needs=["lock"])
async def card_locked(target: Target) -> None:
    """Locking dismisses a card that is shown, and a card is refused, whatever its layout."""
    await _need_cards(target)
    expect_ok(await target.call("show", content=_card("text"), duration=0), "show of a card")
    await target.wait_state("passive")
    await target.lock(True)
    await target.wait_state("idle", timeout=SIGNAL_WINDOW)
    for layout in spec.CARD_LAYOUTS:
        reply = await target.call("show", content=_card(layout))
        expect_code(reply, "locked", f"a {layout} card")


def _expect_end(described: dict[str, Any], what: str, at: float) -> None:
    ends = described["expires_at"]
    expect(
        isinstance(ends, int | float) and abs(ends - at) < 2,
        f"expires_at of {what} must be about {at:.0f}, got {ends!r}",
    )


@check("glance.card_expiry", "2", components=["glance"])
async def card_expiry(target: Target) -> None:
    """A ref needs expires; a card goes after min(duration, expires), also replaced by key; no ref is told."""
    await _need_cards(target)
    ref = spec.CARD_REF.example
    with_ref = {
        "an item": _card("list", items=[{"label": "One", "ref": ref}]),
        "an action": _card("text", actions=[{"label": "Play", "ref": ref}]),
    }
    for where, content in with_ref.items():
        reply = await target.call("show", content=content)
        expect_code(reply, "invalid_request", f"show of a card with a ref in {where} without expires")
        for length, expires, left in ((0, 60, 60), (300, 60, 60), (60, 300, 60)):
            what = f"a card with duration {length} and expires {expires}"
            shown_at = time.time()
            described = await _show_card(target, what, {**content, "expires": expires}, duration=length)
            _expect_end(described, what, shown_at + left)

    async def show_short(**extra: Any) -> None:
        short = _card("text", expires=5)
        expect_ok(await target.call("show", content=short, duration=0, **extra), "show of a short card")

    await show_short()
    await target.wait_state("idle", timeout=5 + EXPIRY_WINDOW)
    old = await show(target, "without an end", key="contract-card")
    replaced_at = time.time()
    await show_short(key="contract-card")
    described = await active(target)
    expect(described["overlay_id"] == old, "a card shown with the key of an overlay must replace it")
    _expect_end(described, "a card that replaces another overlay", replaced_at + 5)
    await target.wait_state("idle", timeout=5 + EXPIRY_WINDOW)


@check("g5.no-bridge", "5", components=["glance"], needs=["bridge"])
async def no_bridge(target: Target) -> None:
    """Without the bridge on the bus, pause_media does nothing and Glance carries on."""
    await target.bridge.stop()
    reply = await target.call("show", **note_content("alone", presentation="fullscreen", pause_media=True))
    expect_ok(reply, "show fullscreen with pause_media and no bridge")
    expect(reply.seconds < EXPIRY_WINDOW, f"the show took {reply.seconds:.1f} s without a bridge")
    await target.wait_state("fullscreen")


@check("g6.forward", "6", components=["glance"], needs=["bridge"])
async def forward(target: Target) -> None:
    """A camera with an entity and no sources goes to Home Assistant through the bridge."""
    content = {"type": "camera", "entity": "camera.contract_door"}
    reply = await target.call("show", content=content)
    expect(
        expect_ok(reply, "show of a camera without sources") == {"overlay_id": None, "forwarded": True},
        f"the result must be {{overlay_id: null, forwarded: true}}, got {reply.result}",
    )
    requests = target.bridge.requests
    expect(len(requests) == 1, "Glance must send one Requests.Glance")
    sent = requests[0]
    expect(sent.get("command") == "show", "the request must name the command show")
    expect(
        sent["arguments"]["content"]["entity"] == "camera.contract_door", "the request must carry the entity"
    )
    expect((await target.state())["state"] == "idle", "nothing is shown before Home Assistant answers")
    target.bridge.connected = False
    reply = await target.call("show", content=content)
    expect_code(reply, "unavailable", "a forwarded camera when no Home Assistant client is connected")


@check("g9.lock", "9", components=["glance"], needs=["lock"])
async def lock(target: Target) -> None:
    """Locked: what shows is dismissed; private content and tv-controls are refused."""
    await show(target, "before the lock")
    await target.lock(True)
    await target.wait_state("idle", timeout=SIGNAL_WINDOW)
    expect_code(
        await target.call("show", content={"type": "camera", "entity": "camera.door"}), "locked", "a camera"
    )
    expect_code(await target.call("open", experience="tv-controls"), "locked", "tv-controls")
    expect_code(
        await target.call("show", content={"type": "notification", "title": "t", "message": "private"}),
        "locked",
        "a notification with text",
    )
    for kind in ("image", "video"):
        url = f"{target.trusted_origin or 'https://untrusted.invalid'}/x"
        reply = await target.call("show", content={"type": kind, "url": url})
        allowed = ("locked",) if target.trusted_origin else ("locked", "untrusted")
        expect(not reply.ok and reply.code in allowed, f"{kind} while locked must be refused with locked")
