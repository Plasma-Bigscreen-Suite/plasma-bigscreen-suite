"""Cards (section 2): each check passes against the reference Glance and fails against a mutant."""

import json

import pytest

from bigscreen_contract import spec
from bigscreen_contract.fakes.bridge import FakeBridge
from bigscreen_contract.fakes.glance import GlanceModel
from bigscreen_contract.fakes.model import Refusal
from bigscreen_contract.fakes.service import TESTING_NAME, TESTING_PATH, build, serve
from tests.fixtures.mutants import ReleasedGlance, rewriting

from .kit import make, run
from .support import dbus_call, execute

REF = "Zm9vYmFyYmF6cXV4MTIzNA"
CHECKS = [f"glance.card_{name}" for name in ("strict", "size", "layouts", "locked", "expiry")]


def on_card(change):
    """A request rewriter that hands the card of a `show`, if there is one, to `change`."""

    def rewrite(text):
        try:
            request = json.loads(text)
        except ValueError:
            return text
        content = request.get("content") if isinstance(request, dict) else None
        if not isinstance(content, dict) or content.get("type") != "card":
            return text
        change(content)
        return json.dumps(request, ensure_ascii=False)

    return rewrite


async def passes_and(check_id, mutant, text):
    """The reference passes `check_id`; `mutant` fails it and the detail names `text`."""
    good = await run(make(GlanceModel), check_id)
    assert good.status == "passed", good.detail
    bad = await run(make(mutant), check_id)
    assert bad.status == "failed" and text in bad.detail, bad.detail


AcceptsUnknownKey = rewriting(GlanceModel, on_card(lambda card: card.pop("zz_unknown", None)))


def _any_schema(card):
    if card.get("schema") == 2:
        card["schema"] = 1


class LocksNothingForCards(GlanceModel):
    async def _show(self, arguments):
        locked, self.locked = self.locked, False
        try:
            return await super()._show(arguments)
        finally:
            self.locked = locked


class OffersFourLayouts(GlanceModel):
    def extra_state(self):
        return {**super().extra_state(), "card_layouts": list(spec.CARD_LAYOUTS[:4])}


class RefusesCharts(GlanceModel):
    async def _show(self, arguments):
        if arguments["content"].get("layout") == "chart":
            raise Refusal("unsupported", "no charts")
        return await super()._show(arguments)


class CountsEscapes(GlanceModel):
    async def _show(self, arguments):
        if len(json.dumps(arguments["content"])) > 11999:  # escapes count too
            raise Refusal("invalid_request", "too large")
        return await super()._show(arguments)


class IgnoresExpires(GlanceModel):
    async def _show(self, arguments):
        content = {k: v for k, v in arguments["content"].items() if k != "expires"}
        return await super()._show({**arguments, "content": content})


async def test_card_unknown_key_is_refused():
    await passes_and("glance.card_strict", AcceptsUnknownKey, "zz_unknown")


async def test_card_of_another_schema_is_unsupported():
    result = await run(make(rewriting(GlanceModel, on_card(_any_schema))), "glance.card_strict")
    assert result.status == "failed" and "schema 2: expected unsupported" in result.detail


class CallsUnknownLayoutInvalid(GlanceModel):
    async def _show(self, arguments):
        if arguments["content"].get("layout") not in spec.CARD_LAYOUTS:
            raise Refusal("invalid_request", "no such layout")
        return await super()._show(arguments)


def _drop_unit(card):
    if card.get("layout") != "chart":
        card.pop("unit", None)


def _drop_bad_images(card):
    items = card.get("items")
    for item in items if isinstance(items, list) else ():
        if isinstance(item, dict) and spec.url_problem(item.get("image")):
            item.pop("image", None)


@pytest.mark.parametrize(
    "mutant, text",
    [
        (CallsUnknownLayoutInvalid, "an unknown layout: expected unsupported"),
        (rewriting(GlanceModel, on_card(_drop_unit)), "with unit"),
        (rewriting(GlanceModel, on_card(_drop_bad_images)), '"image"'),
    ],
    ids=["layout", "unit", "image"],
)
async def test_what_glance_does_not_offer_is_told_from_what_is_malformed(mutant, text):
    await passes_and("glance.card_strict", mutant, text)


async def test_card_over_the_byte_limit_is_refused():
    shorter = rewriting(GlanceModel, on_card(lambda card: card.update(summary="s")))
    await passes_and("glance.card_size", shorter, "a card of 12001 bytes")
    result = await run(make(CountsEscapes), "glance.card_size")
    assert result.status == "failed" and "a card of 12000 bytes" in result.detail


async def test_card_layouts_match_get_state():
    await passes_and("glance.card_layouts", OffersFourLayouts, "card_layouts must be")
    result = await run(make(RefusesCharts), "glance.card_layouts")
    assert result.status == "failed" and "a chart card" in result.detail


async def test_card_refused_while_locked():
    await passes_and("glance.card_locked", LocksNothingForCards, "expected locked")


async def test_card_with_refs_needs_expires():
    def lends(card):
        card.setdefault("expires", 60)

    await passes_and("glance.card_expiry", rewriting(GlanceModel, on_card(lends)), "without expires")
    result = await run(make(IgnoresExpires), "glance.card_expiry")
    assert result.status == "failed" and "expires_at" in result.detail


@pytest.mark.parametrize("check_id", CHECKS)
async def test_a_glance_without_cards_is_not_checked(check_id):
    result = await run(make(ReleasedGlance), check_id)
    assert result.status == "skipped" and "does not list cards" in result.detail


async def test_a_selection_travels_through_the_testing_interface(private_bus, connection):
    bridge = await FakeBridge(connection).start()
    bus, client = await private_bus.connect(), await private_bus.connect()
    served = await serve(bus, build("glance", bus))

    async def select(ref):
        return await dbus_call(client, spec.GLANCE.bus_name, TESTING_PATH, TESTING_NAME, "Select", "s", [ref])

    content = {**spec.CARD_EXAMPLES["list"], "expires": 60, "actions": [{"label": "Play", "ref": REF}]}
    show = {"id": "1", "command": "show", "content": content, "presentation": "interactive"}
    shown = (await execute(client, spec.GLANCE, show))["result"]["overlay_id"]
    assert (await select("x")).error_name == f"{TESTING_NAME}.Error.InvalidArgs"
    bridge.connected = False
    assert (await select(REF)).body == [False] and served.model.state == "interactive"
    bridge.connected = True
    assert (await select(REF)).body == [True] and served.model.state == "idle"
    (request,) = bridge.requests
    assert request["command"] == "select" and request["arguments"] == {"overlay_id": shown, "ref": REF}
    await served.close()
    bus.disconnect()
    client.disconnect()
