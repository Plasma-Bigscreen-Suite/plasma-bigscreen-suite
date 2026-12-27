"""Cards (section 2): each check passes against the reference Glance and fails against a mutant."""

import json
import re

import pytest
from dbus_next.service import signal

from bigscreen_contract import spec
from bigscreen_contract.checks.glance import EMOJI
from bigscreen_contract.fakes.bridge import FakeBridge
from bigscreen_contract.fakes.glance import GlanceModel
from bigscreen_contract.fakes.model import Refusal
from bigscreen_contract.fakes.service import TESTING_NAME, TESTING_PATH, ContractInterface, build, serve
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


def refusing_when(bad, code="invalid_request"):
    """A Glance that refuses a card although the contract allows it: `bad` says which."""

    class Refuses(GlanceModel):
        async def _show(self, arguments):
            content = arguments["content"]
            if content["type"] == "card" and bad(content):
                raise Refusal(code, "stricter than the contract")
            return await super()._show(arguments)

    return Refuses


def _items(card):
    items = card.get("items")
    return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []


def _drop_long_images(card):
    for item in _items(card):
        if len(str(item.get("image", ""))) in range(1025, 2049):
            del item["image"]


def _spaces(card):
    for name in ("title", "summary"):
        if isinstance(card.get(name), str):
            card[name] = card[name].replace("\n", " ")


def _clamp(card):
    for item in _items(card):
        value = item.get("value")
        if isinstance(value, int | float) and not isinstance(value, bool):
            item["value"] = max(-1e308, min(1e308, value))


def _mend(card):
    if isinstance(card.get("title"), str):
        card["title"] = card["title"].encode("utf-8", "replace").decode()


@pytest.mark.parametrize(
    "change, text",
    [
        (_drop_long_images, '"image": "https://trusted'),
        (_spaces, r'title="a\nb"'),
        (_clamp, "1.1e+308"),
        (_mend, "a lone surrogate"),
    ],
    ids=["image-1025", "newline", "chart-value", "surrogate"],
)
async def test_values_the_rulings_refuse_are_probed(change, text):
    result = await run(make(rewriting(GlanceModel, on_card(change))), "glance.card_strict")
    assert result.status == "failed" and text in result.detail, result.detail


@pytest.mark.parametrize(
    "bad",
    [
        lambda card: any("detail" in item for item in _items(card)),
        lambda card: card["layout"] != "chart" and any("unit" in item for item in _items(card)),
        lambda card: "unit" in card,
        lambda card: card["layout"] == "poster_grid" and any("ref" in item for item in _items(card)),
        lambda card: any(len(item.get("label", "")) == 120 for item in _items(card)),
        lambda card: any(len(item.get("text", "")) == 600 for item in _items(card)),
        lambda card: len(_items(card)) == 24,
        lambda card: card["layout"] == "poster_grid" and len(_items(card)) == 12,
        lambda card: len(card.get("actions", ())) == 4,
        lambda card: len(card.get("columns", ())) == 4,
        lambda card: any("" in item.get("values", ()) for item in _items(card)),
    ],
    ids=[
        "detail",
        "unit",
        "chart-unit",
        "poster-ref",
        "label",
        "text",
        "24-items",
        "12-posters",
        "actions",
        "columns",
        "no-value",
    ],
)
async def test_a_glance_stricter_than_the_contract_fails(bad):
    result = await run(make(refusing_when(bad)), "glance.card_layouts")
    assert result.status == "failed" and "a full" in result.detail, result.detail


async def test_an_untrusted_image_is_never_an_error():
    pictured = refusing_when(lambda card: any("image" in item for item in _items(card)), "untrusted")
    result = await run(make(pictured), "glance.card_layouts")
    assert result.status == "failed" and "got untrusted" in result.detail


def _repair(broken, whole):
    """Accepts an image with `broken` in its URL, as a lenient URL library would."""

    def change(card):
        for item in _items(card):
            if isinstance(item.get("image"), str):
                item["image"] = re.sub(broken, whole, item["image"])

    return change


def _name_the_long_layout(card):
    """A name that is too long is taken for one that is only unknown."""
    if len(str(card.get("layout"))) == 65:
        card["layout"] = "zz_unknown"


def _cut_emoji(card):
    for item in _items(card):
        if item.get("label") == EMOJI * 121:
            item["label"] = EMOJI


@pytest.mark.parametrize(
    "change, text",
    [
        (_repair(" ", "%20"), "/a "),
        (_repair(r"\|", "%7C"), "/a|"),
        (_repair("%(?![0-9A-Fa-f]{2})", "%25"), "/a%"),
        (_repair("//@", "//"), "https://@"),
        (_repair(r"1\.999", "1.9"), "192.168.1.999"),
        (_repair("//-", "//"), "https://-"),
        (_repair("%25eth0", ""), "%25eth0"),
        (_repair(r"4\./", "4/"), "https://1.2.3.4./"),
        (_repair(r"\.bc/", ".b/"), "a name of 254 characters"),
        (_repair(r"\.b\./", ".b/"), "253 characters and a final dot"),
        (_repair(r"a{64}\.", "a."), "a label of 64 characters"),
        *[(_repair(re.escape(c), "%00"), "/a" + json.dumps(c)[1:-1]) for c in '"<>\\^`{}'],
        (_name_the_long_layout, 'layout="aaa'),
        (_repair(r"\[1:2\]", "[::1]"), "https://[1:2]"),
        (_repair("9{100,}", "9"), "a port of 5000 digits"),
        (_cut_emoji, "121 emoji"),
    ],
    ids=[
        "space",
        "bar",
        "escape",
        "at",
        "ipv4",
        "hyphen",
        "zone",
        "ipv4-dot",
        "name-254",
        "name-253-dot",
        "label-64",
        *["quote", "less", "greater", "backslash", "caret", "backtick", "open-brace", "close-brace"],
        "layout-65",
        "ipv6",
        "long-port",
        "121-emoji",
    ],
)
async def test_image_and_length_rules_are_probed(change, text):
    result = await run(make(rewriting(GlanceModel, on_card(change))), "glance.card_strict")
    assert result.status == "failed" and text in result.detail, result.detail


@pytest.mark.parametrize(
    "refused, text",
    [
        ("://[^/]*[a-z]:/", "an empty port"),
        (":0+80/", "a port with leading zeros"),
        (r"://\[", "an IPv6 host"),
        (r"://[0-9.]+/", "an IPv4 host"),
        (r"://[^/]*[a-z]\./", "a final dot"),
        ("://[^/]{253}/", "a host of 253 characters"),
    ],
    ids=["empty-port", "zeros", "ipv6", "ipv4", "final-dot", "name-253"],
)
async def test_a_glance_that_refuses_a_valid_host_or_port_fails(refused, text):
    def bad(card):
        return any(re.search(refused, item.get("image", "")) for item in _items(card))

    result = await run(make(refusing_when(bad)), "glance.card_strict")
    assert result.status == "failed" and text in result.detail, result.detail


def _is_float(name, value):
    return lambda card: isinstance(card.get(name), float) and card[name] == value


def _whole_schema(card):
    if isinstance(card.get("schema"), float):
        card["schema"] = int(card["schema"])


@pytest.mark.parametrize(
    "mutant, text",
    [
        (refusing_when(_is_float("schema", 1)), "1.0, 6.0 and 60.0"),
        (refusing_when(_is_float("page_size", 6)), "1.0, 6.0 and 60.0"),
        (refusing_when(_is_float("expires", 60)), "1.0, 6.0 and 60.0"),
        (refusing_when(_is_float("schema", 2)), "schema 2.0: expected unsupported"),
        (rewriting(GlanceModel, on_card(_whole_schema)), "schema=1.5"),
    ],
    ids=["schema", "page_size", "expires", "schema-2.0", "schema-1.5"],
)
async def test_integral_numbers_are_probed(mutant, text):
    result = await run(make(mutant), "glance.card_strict")
    assert result.status == "failed" and text in result.detail, result.detail


def _large(card):
    return len(json.dumps(card, separators=(",", ":"), ensure_ascii=False).encode()) > spec.MAX_CARD_BYTES


def _schema_unseen(card):
    if card.get("layout") == "zz_unknown":
        card["schema"] = 1


@pytest.mark.parametrize(
    "mutant, text",
    [
        (refusing_when(lambda card: card["schema"] == 2 and _large(card)), "schema 2 on a card too large"),
        (refusing_when(lambda card: card["schema"] == 1 and _large(card)), "layout on a card too large"),
        (refusing_when(lambda card: card["schema"] == 2 and "zz_unknown" in card), "schema 2 on a card with"),
        (refusing_when(lambda card: card["schema"] == 1 and "zz_unknown" in card), "layout on a card with"),
        (refusing_when(lambda card: card["layout"] == "Not a name"), "schema 2 with a malformed layout"),
        (rewriting(GlanceModel, on_card(_schema_unseen)), "a malformed schema with an unknown layout"),
    ],
    ids=["size-schema", "size-layout", "keys-schema", "keys-layout", "layout-first", "schema-last"],
)
async def test_the_order_of_judgement_is_probed(mutant, text):
    result = await run(make(mutant), "glance.card_strict")
    assert result.status == "failed" and text in result.detail, result.detail


async def test_a_surrogate_in_an_unknown_key_is_probed():
    forgives = rewriting(GlanceModel, lambda text: text.replace(r', "a\ud800b": 1', ""))
    await passes_and("glance.card_strict", forgives, "surrogate in a key")


async def test_a_glance_that_counts_utf16_units_fails():
    def long(card):
        return any(len(item.get("label", "").encode("utf-16-le")) > 240 for item in _items(card))

    result = await run(make(refusing_when(long)), "glance.card_strict")
    assert result.status == "failed" and "120 emoji" in result.detail, result.detail


def _without_escapes(card):
    """The size without the backslash that `"` and `\\` need."""
    for item in _items(card):
        if "detail" in item:
            item["detail"] = re.sub(r'["\\]', "x", item["detail"])


async def test_card_over_the_byte_limit_is_refused():
    shorter = rewriting(GlanceModel, on_card(lambda card: card.update(summary="s")))
    await passes_and("glance.card_size", shorter, "a card of 12001 bytes")
    unescaped = rewriting(GlanceModel, on_card(_without_escapes))
    result = await run(make(unescaped), "glance.card_size")
    assert result.status == "failed" and "a card of 12001 bytes" in result.detail
    result = await run(make(CountsEscapes), "glance.card_size")
    assert result.status == "failed" and "a card of 12000 bytes" in result.detail


@pytest.mark.parametrize(
    "mutant, text",
    [
        (refusing_when(_large), "a card of 12000 bytes with numbers such as 1.0"),
        (
            rewriting(GlanceModel, lambda text: text.replace('"expires":1e3', '"expires":9')),
            "a card of 12001 bytes with the number 1e3",
        ),
    ],
    ids=["longer", "shorter"],
)
async def test_a_glance_that_counts_numbers_as_spelled_fails(mutant, text):
    await passes_and("glance.card_size", mutant, text)


@pytest.mark.parametrize(
    "pattern, instead, text",
    [("[0-9]{1000,}", "3", "of 5001 digits"), (r"\[{100,}\]{100,}", '"x"', "lists inside each other")],
    ids=["digits", "nesting"],
)
async def test_what_is_hard_to_measure_is_probed(pattern, instead, text):
    mutant = rewriting(GlanceModel, lambda request: re.sub(pattern, instead, request))
    await passes_and("glance.card_size", mutant, text)


async def test_card_layouts_match_get_state():
    await passes_and("glance.card_layouts", OffersFourLayouts, "card_layouts must be")
    result = await run(make(RefusesCharts), "glance.card_layouts")
    assert result.status == "failed" and "a chart card" in result.detail


async def test_card_refused_while_locked():
    await passes_and("glance.card_locked", LocksNothingForCards, "expected locked")


async def test_a_card_on_the_screen_is_dismissed_by_the_lock():
    class Stays(GlanceModel):
        def on_lock(self):
            if self.active.content_type != "card":
                super().on_lock()

    result = await run(make(Stays), "glance.card_locked")
    assert result.status == "failed" and "did not become idle" in result.detail


async def test_a_card_really_goes_at_its_end():
    class OnlySaysSo(GlanceModel):
        def _expire(self, overlay):
            pass

    result = await run(make(OnlySaysSo), "glance.card_expiry")
    assert result.status == "failed" and "did not become idle" in result.detail


async def test_a_card_shown_by_key_brings_its_own_end():
    class KeepsTheOldEnd(GlanceModel):
        def _restart(self, overlay, duration):
            pass

    result = await run(make(KeepsTheOldEnd), "glance.card_expiry")
    assert result.status == "failed" and "replaces another" in result.detail


async def test_a_ref_in_get_state_is_found():
    class Leaks(GlanceModel):
        def extra_state(self):
            return {**super().extra_state(), "refs": list(self.active.refs) if self.active else []}

    result = await run(make(Leaks), "glance.card_expiry")
    assert result.status == "failed" and "get_state carries a ref" in result.detail


async def test_a_ref_in_an_overlay_event_is_found():
    class Leaks(ContractInterface):
        @signal()
        def OverlayEvent(self, event) -> "s":
            return event

        @signal()
        def StateChanged(self):
            active = self.model.active
            self.OverlayEvent(json.dumps({"event": "shown", "refs": active.refs if active else []}))

    result = await run(make(GlanceModel), "glance.card_expiry", interface_class=Leaks)
    assert result.status == "failed" and "OverlayEvent carries a ref" in result.detail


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
